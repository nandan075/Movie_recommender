"""Query-grouped LambdaRank fitting and inference for optimized retrieval."""
import lightgbm as lgb
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.evaluation.protocol import metrics_at
from src.ranking.hybrid import FEATURES
from src.ranking.optimized_retrieval import SOURCES, EMPTY


def candidate_features(engine, query, ids, lists, history):
    frame = engine.baseline.features(query, ids)
    profile = engine.profile(query, history) if query.user is not None else None
    item_rows = engine.factors.movie_rows[ids]
    warm = item_rows >= 0
    shrunk = np.full(len(ids), np.nan, np.float32)
    shrunk[warm] = engine.factors.baseline_mean + engine.factors.baseline_item[item_rows[warm]]
    values = {"base_shrunk_rating": shrunk,
              "profile_cosine": engine.content.embeddings[ids] @ profile if profile is not None else np.nan}
    cooccurrence = engine.cooccurrence(query)
    co_scores = cooccurrence[:, ids].toarray().ravel()
    values["cooccurrence_similarity"] = np.where(
        (engine.degrees[ids] > 0) & any(engine.degrees[anchor] for anchor in query.anchors),
        co_scores, np.nan)
    values["profile_available"] = np.isfinite(values["profile_cosine"])
    for name in SOURCES:
        order = lists.get(name, EMPTY)
        ranks = pd.Index(order).get_indexer(ids) + 1
        values[f"{name}_retrieved"] = (ranks > 0).astype(np.float32)
        values[f"{name}_rank"] = np.where(ranks > 0, ranks, np.nan)
    values["retrieval_source_count"] = sum(values[f"{name}_retrieved"] for name in SOURCES)
    return pd.concat([frame, pd.DataFrame(values, index=frame.index, dtype=np.float32)], axis=1)


def groups(engine, queries, cached, retrieval, histories):
    frames, labels, ids_by_query = [], [], []
    for query, (lists, _) in tqdm(zip(queries, cached, strict=True), total=len(queries),
                                  desc="Construct LambdaRank features"):
        method, k = retrieval["method"], retrieval["k"]
        lists = lists.trimmed(k)
        ids = engine.pool(query, lists, method, k)
        frame = candidate_features(engine, query, ids, lists, histories.get(query.user))
        frames.append(frame)
        labels.append(np.isin(ids, list(query.relevant)).astype(np.int8))
        ids_by_query.append(ids)
    return pd.concat(frames, ignore_index=True), labels, ids_by_query


def sampled_groups(labels, strategy, config):
    """Keep every naturally retrieved positive and sample from unlabeled candidates."""
    rng = np.random.default_rng(config["seed"])
    indices, targets, counts = [], [], []
    start = 0
    for group in labels:
        positive, negative = np.flatnonzero(group), np.flatnonzero(group == 0)
        if len(positive) and len(negative):
            limit = min(len(negative), config["max_negatives"])
            if strategy == "hard":
                chosen = negative[:limit]
            elif strategy == "random":
                chosen = rng.choice(negative, limit, replace=False)
            elif strategy == "mixed":
                hard = limit // 2
                chosen = np.r_[negative[:hard], rng.choice(negative[hard:], limit - hard, replace=False)]
            elif strategy == "all":
                chosen = negative
            else:
                raise ValueError(f"Unknown negative sampling strategy {strategy}")
            local = np.sort(np.r_[positive, chosen])
            indices.append(local + start)
            targets.append(group[local])
            counts.append(len(local))
        start += len(group)
    if not counts:
        raise ValueError("The candidate budget yielded no groups with both retrieved positives and unlabeled movies.")
    return np.concatenate(indices), np.concatenate(targets), counts


def validation_ndcg(model, frame, ids_by_query, queries, baseline):
    scores = model.predict(frame, num_threads=baseline.config["threads"])
    result, start = [], 0
    for ids, query in zip(ids_by_query, queries, strict=True):
        span = scores[start:start + len(ids)]
        start += len(ids)
        if query.user is not None and not query.anchors and query.user not in baseline.factors.user_rows:
            span = baseline.fallback(ids)
        result.append(metrics_at(baseline.sort(ids, span, 10), query.relevant, 10)[2])
    return float(np.mean(result))


def search_ranker(engine, train, validation, validation_queries, config):
    train_frame, train_labels, _ = train
    val_frame, val_labels, val_ids = validation
    val_rows, val_y, val_sizes = sampled_groups(val_labels, "all", config)
    default = dict(learning_rate=0.05, num_leaves=31, max_depth=-1,
                   min_child_samples=10 if config["smoke"] else 25,
                   n_estimators=config["rank_iterations"], colsample_bytree=1.0, subsample=1.0,
                   reg_alpha=0.0, reg_lambda=1.0)
    rng = np.random.default_rng(config["seed"])
    report = []
    best = None

    def fit(strategy, parameters, columns):
        nonlocal best
        train_rows, train_y, train_sizes = sampled_groups(train_labels, strategy, config)
        model = lgb.LGBMRanker(objective="lambdarank", metric="ndcg", max_bin=127,
                               deterministic=True, force_col_wise=True, random_state=config["seed"],
                               verbosity=-1, device_type="cpu", n_jobs=config["threads"],
                               subsample_freq=1, lambdarank_truncation_level=13, **parameters)
        model.fit(train_frame.iloc[train_rows][columns], train_y, group=train_sizes,
                  eval_set=[(val_frame.iloc[val_rows][columns], val_y)], eval_group=[val_sizes],
                  eval_at=(10,), callbacks=[lgb.early_stopping(config["early_stopping"], verbose=False)])
        ndcg = validation_ndcg(model.booster_, val_frame[columns], val_ids, validation_queries, engine.baseline)
        record = dict(strategy=strategy, features="original" if len(columns) == len(FEATURES) else "expanded",
                      parameters=parameters, validation_ndcg10=ndcg, best_iteration=model.best_iteration_,
                      training_rows=len(train_rows), training_groups=len(train_sizes),
                      training_positives=int(train_y.sum()), early_stopping_groups=len(val_sizes))
        print(f"Ranker trial {len(report) + 1}: {strategy} / {record['features']} / NDCG@10={ndcg:.5f}",
              flush=True)
        report.append(record)
        if best is None or ndcg > best[0]["validation_ndcg10"]:
            best = (record, model.booster_)

    columns = train_frame.columns.tolist()
    for strategy in ("random", "hard", "mixed"):
        fit(strategy, default, columns)
    strategy = best[0]["strategy"]
    for _ in range(config["random_trials"]):
        depth = int(rng.choice([-1, 5, 7, 9]))
        parameters = dict(learning_rate=float(rng.choice([0.025, 0.045, 0.075, 0.1])),
                          num_leaves=min(int(rng.choice([15, 31, 47, 63])), 2**depth if depth > 0 else 63),
                          max_depth=depth, min_child_samples=int(rng.choice([10, 25, 50, 90])),
                          n_estimators=max(8, round(config["rank_iterations"] * float(rng.choice([0.7, 1, 1.4])))),
                          colsample_bytree=float(rng.choice([0.7, 0.85, 1.])),
                          subsample=float(rng.choice([0.65, 0.8, 1.])),
                          reg_alpha=float(rng.choice([0., 0.1, 0.5, 2.])),
                          reg_lambda=float(rng.choice([0.1, 1., 3., 8.])))
        fit(strategy, parameters, columns)
    fit(best[0]["strategy"], best[0]["parameters"], list(FEATURES))
    return best, report


def optimized_scores(engine, model, query, ids, lists, history, frame=None):
    if not len(ids) or (query.user is not None and not query.anchors
                       and query.user not in engine.factors.user_rows):
        return engine.baseline.fallback(ids)
    if frame is None:
        frame = candidate_features(engine, query, ids, lists, history)
    return model.predict(frame[model.feature_name()], num_threads=1)
