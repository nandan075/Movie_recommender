"""Grouped development experiments with query-disjoint first-stage predictions."""
from time import perf_counter

import lightgbm as lgb
import numpy as np
from sklearn.linear_model import Ridge

from src.evaluation.optimization_metrics import quality, retrieval_quality
from src.ranking.features07 import LIGHT, SOURCE, NAMES, INDEX
from src.ranking.ranker06 import has_preference


SAMPLERS = ("random", "popularity", "semantic", "collaborative", "retrieval", "legacy_hard", "mixed",
            "popularity_matched", "source_hard")
LIGHT_NAMES = LIGHT + SOURCE
COLD_MASK = ("log_popularity", "cf_similarity", "predicted_rating", "cooccurrence", "conditional_cooccurrence",
             "relative_popularity", "agreement", "base_rating", "novelty", "latent_history",
             "liked_cooccurrence", "history_popularity_gap", "fusion_order", "source_count", "rrf", "weighted")
ABLATIONS = {
    "no_popularity": ("log_popularity", "relative_popularity", "novelty", "history_popularity_gap",
                      "popularity_", "genre_pop_", "language_pop_"),
    "no_availability": ("missing_", "has_factor", "cold", "has_overview", "user_factor", "_present"),
    "no_source": (*SOURCE, "source_count", "rrf", "weighted", "fusion_order"),
    "no_content": ("semantic", "overview_cosine", "content_score", "genre", "cast", "keywords",
                   "directors", "same_language", "year_gap", "agreement"),
    "no_history": ("history_", "mean_cosine", "max_cosine", "rating_cosine", "recent_cosine",
                   "latent_history", "genre_preference", "language_preference", "liked_cooccurrence", "user_factor")
}


def sampled(group, strategy, limit, rng):
    pos, neg = np.flatnonzero(group.y), np.flatnonzero(group.y == 0)
    if not len(pos) or not len(neg):
        return np.empty(0, np.int32)
    limit = min(limit, len(neg))
    pop = group.x[:, INDEX["log_popularity"]]
    if strategy == "natural" or limit == len(neg):
        chosen = neg
    elif strategy == "random":
        chosen = rng.choice(neg, limit, replace=False)
    elif strategy == "popularity":
        weights = np.exp(0.5 * pop[neg].astype(float))
        chosen = rng.choice(neg, limit, replace=False, p=weights / weights.sum())
    elif strategy == "popularity_matched":
        bins = np.floor(pop).astype(int)
        weights = np.bincount(bins[pos], minlength=int(bins.max() + 1))[bins[neg]] + 0.25
        chosen = rng.choice(neg, limit, replace=False, p=weights / weights.sum())
    elif strategy == "mixed":
        chunks = np.array_split(neg, 3)
        chosen = np.concatenate([rng.choice(part, n, replace=False)
                                 for part, n in zip(chunks, map(len, np.array_split(neg[:limit], 3)), strict=True)])
    else:
        scores = {"semantic": group.x[:, INDEX["semantic"]],
                  "collaborative": np.fmax(group.x[:, INDEX["cf_similarity"]], group.x[:, INDEX["predicted_rating"]]),
                  "retrieval": -group.x[:, INDEX["fusion_order"]], "legacy_hard": group.old_score,
                  "source_hard": group.x[:, INDEX["source_count"]] + group.x[:, INDEX["rrf"]]}[strategy]
        chosen = neg[np.argsort(-np.nan_to_num(scores[neg], nan=-np.inf), kind="stable")[:limit]]
    return np.sort(np.r_[pos, chosen])


def simulate_cold(frame, rng):
    # Mask an independent sample of warm training rows, preserving binary relevance.
    mask = (frame[:, INDEX["has_factor"]] > 0) & (rng.random(len(frame)) < 0.20)
    for col in (*COLD_MASK, *SOURCE):
        frame[mask, INDEX[col]] = np.nan
    for col in ("missing_cf", "missing_rating", "cold"):
        frame[mask, INDEX[col]] = 1
    frame[mask, INDEX["has_factor"]] = 0
    return int(mask.sum())


def grouped(groups, strategy, limit, seed, mask=False):
    rng = np.random.default_rng(seed)
    data, labels, sizes = [], [], []
    for group in groups:
        chosen = sampled(group, strategy, limit, rng)
        if len(chosen):
            data.append(group.x[chosen])
            labels.append(group.y[chosen])
            sizes.append(len(chosen))
    if not sizes:
        raise ValueError("No groups contain a naturally retrieved positive and an unlabeled candidate.")
    frame = np.concatenate(data)
    masked = simulate_cold(frame, rng) if mask else 0
    return frame, np.concatenate(labels), sizes, masked


def params(config, small=False):
    return dict(objective="lambdarank", metric="ndcg", verbosity=-1, random_state=config["seed"],
                deterministic=True, force_col_wise=True, n_jobs=config["threads"], max_bin=127,
                num_leaves=15 if small else 31, max_depth=5 if small else 7, learning_rate=0.055,
                min_child_samples=5 if config["smoke"] else 30, n_estimators=config["small_rounds"] if small
                else config["rounds"], colsample_bytree=0.9, subsample=0.9, subsample_freq=1,
                reg_alpha=0.1, reg_lambda=1., lambdarank_truncation_level=13)


def train(groups, names, parameters, config, strategy="natural", limit=0, validation=None, mask=False):
    start = perf_counter()
    x, y, sizes, masked = grouped(groups, strategy, limit, config["seed"], mask)
    columns = [INDEX[name] for name in names]
    model = lgb.LGBMRanker(**parameters)
    kwargs = {}
    if validation is not None:
        vx, vy, vs, _ = grouped(validation, "natural", 0, config["seed"])
        kwargs.update(eval_set=[(vx[:, columns], vy)], eval_group=[vs], eval_at=(10,),
                      callbacks=[lgb.early_stopping(config["patience"], verbose=False)])
    model.fit(x[:, columns], y, group=sizes, feature_name=list(names), **kwargs)
    return model.booster_, dict(training_seconds=perf_counter() - start, groups=len(sizes), rows=len(y),
                                positives=int(y.sum()), masked=masked, iterations=model.booster_.current_iteration())


def predict(model, x):
    if isinstance(model, str):
        return x[:, INDEX[model]]
    if isinstance(model, dict):
        return np.nan_to_num(x[:, :len(LIGHT_NAMES)]) @ np.asarray(model["coef"]) + model["intercept"]
    return model.predict(np.ascontiguousarray(x[:, [INDEX[n] for n in model.feature_name()]]), num_threads=1)


def order(ctx, query, ids, scores, k):
    if not has_preference(ctx.engine, query):
        scores = ctx.engine.base.fallback(ids)
    return ctx.engine.base.sort(ids, scores, k)


def validation_score(ctx, groups, model, permutation=None):
    scores = []
    outputs = []
    rng = np.random.default_rng(ctx.cfg["seed"])
    for group in groups:
        x = group.x
        if permutation is not None:
            x = x.copy()
            x[:, permutation] = x[rng.permutation(len(x)), permutation]
        values = predict(model, x)
        ranked = order(ctx, group.query, group.ids, values, 20)
        outputs.append(ranked)
        scores.append(quality(ranked, group.query.relevant))
    ndcg = np.asarray([row["ndcg10"] for row in scores])
    segments = {}
    for label, mask in (("cold", ctx.cohort.cold), ("tail", ctx.cohort.tail)):
        segment = []
        for group, ranked in zip(groups, outputs, strict=True):
            targets = frozenset(i for i in group.query.relevant if mask[i])
            if targets:
                segment.append(quality(ranked, targets)["ndcg10"])
        segments[label] = {"queries": len(segment), "ndcg10": float(np.mean(segment)) if segment else None}
    exposed = np.concatenate(outputs)
    return dict(ndcg10=float(ndcg.mean()), query_std=float(ndcg.std()), recall10=float(np.mean([s["recall10"] for s in scores])),
                coverage=len(np.unique(exposed)) / len(ctx.engine.ids), segments=segments,
                mean_log_popularity=float(ctx.features.legacy.pop[exposed].mean()) if len(exposed) else None)


def shortlist(ctx, group, first, history, k):
    ranked = order(ctx, group.query, group.ids, predict(first, group.x), k)
    sort = np.argsort(group.ids)
    indices = sort[np.searchsorted(group.ids[sort], ranked)]
    sub = group.take(indices)
    sub.x = ctx.features.rich(group.query, ranked, sub.x[:, :len(LIGHT_NAMES)], history)
    return sub


def linear(groups, cfg):
    x, y, _, _ = grouped(groups, "random", cfg["negative_caps"][0], cfg["seed"])
    estimator = Ridge(alpha=10.).fit(np.nan_to_num(x[:, :len(LIGHT_NAMES)]), y)
    return {"coef": estimator.coef_.tolist(), "intercept": float(estimator.intercept_)}


def fit_experiments(ctx, training, val, injected, previous_pools, histories, valid_history):
    cfg = ctx.cfg
    result, models = [], {}
    standard = params(cfg)
    cap = cfg["negative_caps"][0]

    def trial(name, strategy, limit, options, columns=NAMES, source=None, target=None, mask=False):
        tr, va = source if source is not None else training, target if target is not None else val
        model, log = train(tr, columns, options, cfg, strategy, limit, va, mask)
        metrics = validation_score(ctx, va, model)
        train_probe = validation_score(ctx, tr[:cfg["train_probe"]], model)
        record = dict(name=name, strategy=strategy, negative_cap=limit, params=options, **log, **metrics,
                      train_probe_ndcg=train_probe["ndcg10"], feature_count=len(columns))
        result.append(record)
        models[name] = model
        print(f"{ctx.mode} {name} validation NDCG@10 {metrics['ndcg10']:.5f}", flush=True)
        return record

    natural = trial("natural", "natural", 0, standard)
    if any(g.y.any() and not g.y.all() for g in previous_pools):
        trial("training_pool04", "natural", 0, standard, source=previous_pools)
    else:
        ctx.skipped.append(dict(mode=ctx.mode, experiment="training_pool04", reason="No usable groups"))
    sampling = [trial(f"{s}_{n}", s, n, standard) for s in SAMPLERS for n in cfg["negative_caps"]]
    hard = max([r for r in sampling if r["strategy"] in SAMPLERS[2:]], key=lambda r: r["ndcg10"])
    best = max([natural, *sampling], key=lambda r: r["ndcg10"])
    strategy, limit = best["strategy"], best["negative_cap"]
    variants = [best]
    for objective, level in (("rank_xendcg", None), ("lambdarank", 10), ("lambdarank", 25)):
        opts = dict(standard, objective=objective)
        if level is None:
            opts.pop("lambdarank_truncation_level")
        else:
            opts["lambdarank_truncation_level"] = level
        variants.append(trial(f"objective_{objective}_{level}", strategy, limit, opts))
    rng = np.random.default_rng(cfg["seed"])
    current = max(variants, key=lambda r: r["ndcg10"])
    for i in range(cfg["trials"]):
        options = dict(current["params"], num_leaves=int(rng.choice([15, 31, 47])), max_depth=int(rng.choice([6, 8, -1])),
                       min_child_samples=int(rng.choice([10, 35, 65])), learning_rate=float(rng.choice([0.03, 0.07])),
                       n_estimators=int(cfg["rounds"] * rng.choice([0.8, 1.25])),
                       colsample_bytree=float(rng.choice([0.7, 1.])), subsample=float(rng.choice([0.75, 1.])),
                       reg_alpha=float(rng.choice([0., 0.4])), reg_lambda=float(rng.choice([0.3, 3.])))
        variants.append(trial(f"search_{i}", strategy, limit, options))
    single = max(variants, key=lambda r: r["ndcg10"])
    options = single["params"]
    for name, prefixes in ABLATIONS.items():
        if name == "no_history" and ctx.mode == "movie":
            continue
        columns = [n for n in NAMES if not n.startswith(prefixes) and not (name == "no_availability" and n.endswith("_present"))]
        trial(name, strategy, limit, options, columns)
    trial("positive_injection_training_only", "natural", 0, standard, source=injected)
    cold = trial("simulated_cold", strategy, limit, options, mask=True)
    cold = max([cold, next(r for r in result if r["name"] == "no_popularity")], key=lambda r: r["ndcg10"])
    light, _ = train(training, LIGHT_NAMES, params(cfg, True), cfg)
    firsts = {"weighted": "weighted", "rrf": "rrf", "history": "history_cosine",
              "linear": linear(training, cfg), "small_lgb": light}
    first_report = {name: validation_score(ctx, val, model) for name, model in firsts.items()}
    first_name = max(first_report, key=lambda n: first_report[n]["ndcg10"])
    first = firsts[first_name]
    # Disjoint query folds. No stage-one early stopping on the held-out fold.
    oof = [first] * len(training)
    if first_name in {"small_lgb", "linear"}:
        folds = np.random.default_rng(cfg["seed"]).permutation(len(training)) % 3
        for fold in range(3):
            subset = [g for i, g in enumerate(training) if folds[i] != fold]
            fitted = (linear(subset, cfg) if first_name == "linear" else
                      train(subset, LIGHT_NAMES, params(cfg, True), cfg)[0])
            for index in np.flatnonzero(folds == fold):
                oof[index] = fitted
    stages = {}
    for k in cfg["shortlists"]:
        tr = [shortlist(ctx, g, model, histories.get(g.query.user), k) for g, model in zip(training, oof, strict=True)]
        va = [shortlist(ctx, g, first, valid_history.get(g.query.user), k) for g in val]
        try:
            stages[k] = trial(f"stage2_{k}", strategy, limit, options, source=tr, target=va)
        except ValueError as error:
            if "No groups contain" not in str(error):
                raise
            ctx.skipped.append({"mode": ctx.mode, "experiment": f"stage2_{k}", "reason": str(error)})
    selected = {"single": single["name"], "hard": hard["name"], "cold": cold["name"]}
    for label, name in selected.items():
        ctx.models[label] = models[name]
    ctx.first = first
    ctx.models["light"] = light
    for k, record in stages.items():
        ctx.models[f"stage2_{k}"] = models[record["name"]]
    importance = {}
    winner = ctx.models["single"]
    gain = winner.feature_importance(importance_type="gain")
    for i in gain.argsort()[-8:]:
        col = winner.feature_name()[i]
        importance[col] = {"gain": float(gain[i]), "permuted_ndcg10":
                           validation_score(ctx, val[:cfg["permutation_queries"]], winner, INDEX[col])["ndcg10"]}
    return dict(trials=result, chosen=selected, first_stage=first_report, first_name=first_name,
                shortlist_sizes=list(stages), permutation=importance, permutation_baseline=validation_score(
                    ctx, val[:cfg["permutation_queries"]], winner)["ndcg10"])
