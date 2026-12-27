"""Array-based features and validation-only LambdaRank selection."""
import lightgbm as lgb
import numpy as np

from src.evaluation.protocol import metrics_at
from src.ranking.optimized_retrieval import EMPTY
from src.ranking.retrieval06 import FIELDS, SOURCE_WEIGHT


CORE = ("anchor_cosine", "mf_item_cosine", "mf_rating", "log_popularity", "release_year_gap",
        "has_overview", "cf_available", *(f"overlap_{field}" for field in FIELDS))
ADDED = ("profile_long_cosine", "profile_recent_cosine", "mf_history_cosine", "history_size_log",
         "novelty", "profile_available", "short_profile_available", "history_cf_available",
         "genre_preference", "language_preference", "source_count",
         *(f"{name}_{value}" for name in SOURCE_WEIGHT for value in ("present", "rank")))
FEATURES06 = (*CORE, *ADDED)


class FeatureBuilder:
    def __init__(self, engine):
        self.engine = engine
        counts = engine.factors.counts
        self.log_popularity = np.log1p(counts).astype(np.float32)
        self.novelty = -np.log2((counts + 1) / (counts.sum() + len(counts))).astype(np.float32)

    def values(self, query, ids, lists, history, vectorized=True):
        engine = self.engine
        vectors = engine.embeddings[ids]
        _, profile, short, rich_cf = engine.contexts(query, history)
        semantic = engine.legacy.content.semantic_profile(query)
        sim, score = engine.factors.scores(query, ids, min_history=engine.base.config["min_history"])
        rows = engine.factors.movie_rows[ids]
        known = rows >= 0
        history_cf = np.full(len(ids), np.nan, np.float32)
        if rich_cf is not None:
            history_cf[known] = engine.factors.unit_items[rows[known]] @ rich_cf
        anchor_years = engine.years[list(query.anchors)]
        anchor_years = anchor_years[np.isfinite(anchor_years)]
        pairs = {f"overlap_{field}": engine.metadata.pair(field, query.anchors, ids, vectorized=vectorized)
                 for field in FIELDS}
        values = dict(anchor_cosine=vectors @ semantic if semantic is not None else np.nan,
                      mf_item_cosine=sim, mf_rating=score, cf_available=known.astype(np.float32),
                      log_popularity=self.log_popularity[ids], novelty=self.novelty[ids],
                      has_overview=engine.has_overview[ids],
                      release_year_gap=np.min(np.abs(engine.years[ids, None] - anchor_years), axis=1)
                      if len(anchor_years) else np.nan,
                      profile_long_cosine=vectors @ profile if query.user is not None and profile is not None else np.nan,
                      profile_recent_cosine=vectors @ short if short is not None else np.nan,
                      mf_history_cosine=history_cf, history_size_log=np.log1p(query.history_size),
                      profile_available=query.user is not None and profile is not None,
                      short_profile_available=short is not None, history_cf_available=np.isfinite(history_cf))
        for field, name in (("genres", "genre_preference"), ("original_language", "language_preference")):
            result = np.full(len(ids), np.nan, np.float32)
            if history is not None:
                tokens = engine.metadata.tokens[field]
                observed = tokens[history.movies].ravel()
                observed = observed[observed > 0]
                if len(observed):
                    keys, counts = np.unique(observed, return_counts=True)
                    candidate = tokens[ids]
                    positions = np.searchsorted(keys, candidate).clip(max=len(keys) - 1)
                    result = (np.where(keys[positions] == candidate, counts[positions], 0).sum(axis=1) /
                              len(observed)).astype(np.float32)
                    result[engine.metadata.lengths[field][ids] == 0] = np.nan
            values[name] = result
        values.update(pairs)
        source_count = np.zeros(len(ids), dtype=np.float32)
        for name in SOURCE_WEIGHT:
            ordered = lists.get(name, EMPTY)
            if len(ordered):
                sort = np.argsort(ordered)
                positions = np.searchsorted(ordered[sort], ids).clip(max=len(sort) - 1)
                present = ordered[sort[positions]] == ids
                ranks = np.where(present, sort[positions] + 1, np.nan)
            else:
                present = np.zeros(len(ids), dtype=bool)
                ranks = np.full(len(ids), np.nan)
            values[f"{name}_present"], values[f"{name}_rank"] = present, ranks
            source_count += present
        values["source_count"] = source_count
        output = np.empty((len(ids), len(FEATURES06)), dtype=np.float32)
        for i, col in enumerate(FEATURES06):
            output[:, i] = values[col]
        return output


def groups(builder, queries, histories, spec):
    frames, lists, labels = [], [], []
    for query in queries:
        history = histories.get(query.user)
        ids, sources, _, _ = builder.engine.pool(query, spec, history)
        frames.append(builder.values(query, ids, sources, history))
        lists.append(ids)
        labels.append(np.isin(ids, list(query.relevant)).astype(np.int8))
    return np.concatenate(frames), lists, labels


def sample_negatives(labels, ids, strategy, counts, config):
    offset = 0
    targets, rows, sizes = [], [], []
    rng = np.random.default_rng(config["seed"])
    for group, movies in zip(labels, ids, strict=True):
        positive, negative = np.flatnonzero(group), np.flatnonzero(group == 0)
        if len(positive) and len(negative):
            cap = min(config["max_negatives"], len(negative))
            if strategy == "all":
                chosen = negative
            elif strategy == "hard":
                chosen = negative[:cap]
            elif strategy == "popularity":
                probability = np.sqrt(1. + counts[movies[negative]])
                chosen = rng.choice(negative, cap, replace=False, p=probability / probability.sum())
            elif strategy == "mixed":
                hard = cap // 2
                chosen = np.r_[negative[:hard], rng.choice(negative[hard:], cap - hard, replace=False)]
            elif strategy == "random":
                chosen = rng.choice(negative, cap, replace=False)
            else:
                raise ValueError(f"Unsupported negative sampling {strategy}")
            selected = np.sort(np.r_[positive, chosen])
            rows.append(selected + offset)
            targets.append(group[selected])
            sizes.append(len(selected))
        offset += len(group)
    if not sizes:
        raise ValueError("No candidate group contains a retrieved positive and an unlabeled candidate.")
    return np.concatenate(rows), np.concatenate(targets), sizes


def has_preference(engine, query):
    return bool(query.anchors or (query.user in engine.factors.user_rows
                                  and query.history_size >= engine.base.config["min_history"]))


def score06(engine, booster, query, ids, features):
    if not len(ids) or not has_preference(engine, query):
        return engine.base.fallback(ids)
    columns = [FEATURES06.index(name) for name in booster.feature_name()]
    return booster.predict(np.ascontiguousarray(features[:, columns]), num_threads=1)


def fit06(builder, training, validation, validation_queries, config):
    train_frame, train_ids, train_y = training
    valid_frame, valid_ids, valid_y = validation
    engine = builder.engine
    counts = engine.factors.counts
    valid_rows, valid_target, valid_sizes = sample_negatives(valid_y, valid_ids, "all", counts, config)
    default = dict(num_leaves=31, max_depth=-1, learning_rate=0.05, min_child_samples=15,
                   n_estimators=config["rank_iterations"], colsample_bytree=0.85, subsample=0.85,
                   reg_alpha=0.1, reg_lambda=1.0)
    records, best = [], None

    def trial(strategy, parameters, columns):
        nonlocal best
        idx = [FEATURES06.index(name) for name in columns]
        rows, train_target, train_sizes = sample_negatives(train_y, train_ids, strategy, counts, config)
        model = lgb.LGBMRanker(objective="lambdarank", metric="ndcg", verbosity=-1, max_bin=127,
                               random_state=config["seed"], deterministic=True, force_col_wise=True,
                               n_jobs=config["threads"], subsample_freq=1, lambdarank_truncation_level=13,
                               **parameters)
        model.fit(train_frame[np.ix_(rows, idx)], train_target, group=train_sizes,
                  eval_set=[(valid_frame[np.ix_(valid_rows, idx)], valid_target)], eval_group=[valid_sizes],
                  feature_name=list(columns), eval_at=(10,),
                  callbacks=[lgb.early_stopping(config["early_stopping"], verbose=False)])
        scores = model.booster_.predict(valid_frame[:, idx], num_threads=config["threads"])
        offset, quality = 0, []
        for query, ids in zip(validation_queries, valid_ids, strict=True):
            values = scores[offset:offset + len(ids)] if has_preference(engine, query) else engine.base.fallback(ids)
            quality.append(float(metrics_at(engine.base.sort(ids, values, 10), query.relevant, 10)[2]))
            offset += len(ids)
        row = dict(strategy=strategy, features="expanded" if len(columns) == len(FEATURES06) else "core",
                   validation_ndcg10=float(np.mean(quality)), parameters=parameters, best_iteration=model.best_iteration_,
                   training_groups=len(train_sizes), training_rows=len(rows), early_stopping_groups=len(valid_sizes))
        records.append(row)
        print(f"06 ranker trial {len(records)} {strategy} {row['features']} NDCG@10={row['validation_ndcg10']:.5f}",
              flush=True)
        if best is None or row["validation_ndcg10"] > best[0]["validation_ndcg10"]:
            best = row, model.booster_

    for strategy in ("random", "popularity", "hard", "mixed"):
        trial(strategy, default, FEATURES06)
    rng = np.random.default_rng(config["seed"])
    strategy = best[0]["strategy"]
    for _ in range(config["rank_trials"]):
        params = dict(default, learning_rate=float(rng.choice([0.025, 0.045, 0.08])),
                      num_leaves=int(rng.choice([15, 23, 31])), max_depth=int(rng.choice([5, 8, -1])),
                      min_child_samples=int(rng.choice([10, 25, 45])),
                      colsample_bytree=float(rng.choice([0.65, 0.85, 1.])),
                      subsample=float(rng.choice([0.65, 0.85, 1.])),
                      reg_alpha=float(rng.choice([0., 0.15, 0.6])), reg_lambda=float(rng.choice([0.5, 1., 3.])),
                      n_estimators=int(round(config["rank_iterations"] * rng.choice([0.8, 1., 1.2]))))
        trial(strategy, params, FEATURES06)
    trial(best[0]["strategy"], best[0]["parameters"], CORE)
    return best, records
