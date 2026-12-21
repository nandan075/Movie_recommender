"""Query-paired evaluation, legacy equivalence, diagnostics and direct request timers."""
from collections import defaultdict
from time import perf_counter

import numpy as np
from scipy.stats import binomtest
from tqdm.auto import tqdm

from src.evaluation.ann06 import percentiles
from src.evaluation.benchmark06 import stratified, summarize
from src.evaluation.optimization_metrics import memory_sample, quality, retrieval_quality, paired_bootstrap
from src.evaluation.protocol import eligible, Query
from src.ranking.features07 import (Group, INDEX, NAMES, elapsed, frozen05, legacy_sources,
                                    candidate_features, optimized_scores, score06, validate_query)
from src.ranking.retrieval06 import RequestCache
from src.ranking.training07 import LIGHT_NAMES, order, predict


def summary(values):
    values = np.asarray(values, dtype=float)
    valid = values[np.isfinite(values)]
    return dict(count=len(values), missing=int(len(values) - len(valid)),
                mean=float(valid.mean()) if len(valid) else None,
                quantiles=[float(v) for v in np.percentile(valid, [5, 25, 50, 75, 95])] if len(valid) else [])


def equiv(ctx, queries, hist, old):
    checks, profiles = [], defaultdict(list)
    for q in queries:
        for source in ("04", "06"):
            ids = ctx.engine.base.candidates(q) if source == "04" else ctx.engine.pool(q, ctx.spec, hist.get(q.user))[0]
            a, sa, la, ta = frozen05(ctx, q, ids, old.get(q.user), False)
            b, sb, lb, tb = frozen05(ctx, q, ids, old.get(q.user), True)
            for kind, timings in (("original", ta), ("optimized", tb)):
                for key, ms in timings.items():
                    profiles[kind + "_" + key].append(ms)
            ra, rb = [ctx.engine.base.sort(ids, s, 20) for s in (sa, sb)]
            finite = np.isfinite(a) & np.isfinite(b)
            delta = np.max(np.abs(a[finite] - b[finite]), initial=0.)
            categorical = [i for i, n in enumerate(ctx.models["05"].feature_name())
                           if n.endswith(("_available", "_retrieved", "_rank")) or n in
                           {"same_language", "has_overview", "retrieval_source_count", "metadata_fields"}]
            tests = {"source_ids": all(np.array_equal(la[k], lb[k]) for k in la),
                     "ordered_discrete_features": np.array_equal(a[:, categorical], b[:, categorical], equal_nan=True),
                     "missing": np.array_equal(np.isnan(a), np.isnan(b)),
                     "features": np.allclose(a, b, equal_nan=True, rtol=1e-6, atol=1e-6),
                     "predictions": np.allclose(sa, sb, equal_nan=True, rtol=1e-6, atol=1e-6),
                     "top20": np.array_equal(ra, rb),
                     "ndcg10": quality(ra, q.relevant)["ndcg10"] == quality(rb, q.relevant)["ndcg10"]}
            checks.append(dict(pool=source, passed=all(tests.values()), tests=tests, maximum_feature_error=float(delta)))
    return {"checks": checks, "passed": bool(checks) and all(item["passed"] for item in checks),
            "profile": {name: percentiles(times) for name, times in profiles.items()},
            "feature_order": ctx.models["05"].feature_name(), "absolute_and_relative_tolerance": 1e-6}


def old_scores(ctx, q, ids):
    frame = ctx.engine.base.features(q, ids)
    return ctx.engine.base.model_scores(ctx.models["04"], q, ids, frame)


def group_for(ctx, q, ids, lists, history):
    light = ctx.features.light(q, ids, lists, history)
    x = ctx.features.rich(q, ids, light, history)
    return Group(q, ids, x, np.isin(ids, list(q.relevant)).astype(np.int8), old_scores(ctx, q, ids), len(ids))


def development(ctx, data, split):
    queries, histories, old, _ = data
    groups, injected, probe, rank_rows, source_counts = [], [], defaultdict(list), [], defaultdict(list)
    previous_pools = []
    flags = defaultdict(list)
    budget_metrics = defaultdict(list)
    diagnostic_keys = {q.key for q in stratified(queries, ctx.cfg["diagnostic_queries"], ctx.cfg["seed"] + 11)}
    feature_probes = 0
    for i, q in enumerate(tqdm(queries, desc=f"{ctx.mode} {split} diagnostics")):
        ids, lists, _, _ = ctx.engine.pool(q, ctx.spec, histories.get(q.user))
        group = group_for(ctx, q, ids, lists, histories.get(q.user))
        groups.append(group)
        if split == "rank_train":
            previous_pools.append(group_for(ctx, q, ctx.engine.base.candidates(q), lists, histories.get(q.user)))
            # Counterfactual training augmentation only. Recompute features without exposing injection status.
            missed = np.setdiff1d(np.fromiter(q.relevant, np.int32), ids)
            missed = missed[eligible(missed, q, ctx.engine.release)]
            rng = np.random.default_rng(ctx.cfg["seed"] + i)
            sample = rng.permutation(missed)[:ctx.cfg["inject_limit"]]
            if len(sample):
                mixed = np.insert(ids, np.sort(rng.integers(len(ids) + 1, size=len(sample))), sample)
                expanded = group_for(ctx, q, mixed, lists, histories.get(q.user))
                expanded.natural = len(ids)
                injected.append(expanded)
            else:
                injected.append(group)
        for name, movies in lists.items():
            hits = np.isin(movies, list(q.relevant))
            source_counts[name].append([len(movies), int(hits.sum()), float(hits.sum() / len(q.relevant))])
        if q.key not in diagnostic_keys:
            continue
        frozen_x = ctx.features.original.values(q, ids, lists, histories.get(q.user))
        scores = score06(ctx.engine, ctx.models["06"], q, ids, frozen_x)
        ranked = ctx.engine.base.sort(ids, scores, len(ids))
        hit = group.y.astype(bool)
        cold = ctx.cohort.cold[ids]
        cold_targets = {movie for movie in q.relevant if ctx.cohort.cold[movie]}
        for label, mask in (("positive", hit), ("unlabeled", ~hit), ("cold_positive", hit & cold),
                            ("warm_positive", hit & ~cold), ("cold_unlabeled", ~hit & cold)):
            flags[label].extend(scores[mask].tolist())
        for name, movies in lists.items():
            targets = set(movies) & q.relevant
            if targets:
                probe["ndcg_from_" + name].append(quality(ranked, targets)["ndcg10"])
        for name, movies in (("before", ids), ("after", ranked)):
            positions = np.flatnonzero(np.isin(movies, list(q.relevant))) + 1
            probe["rank_" + name].extend(positions.tolist())
        rank_rows.append(dict(query=i, targets=len(q.relevant), retrieved=int(hit.sum()),
                              cold_targets=len(cold_targets), cold_retrieved=int((cold & hit).sum()),
                              cold_top10=len(set(ranked[:10]) & cold_targets),
                              ndcg10=quality(ranked, q.relevant)["ndcg10"], **retrieval_quality(ids, q.relevant)))
        for name, vals in zip(NAMES, group.x.T, strict=True):
            probe["06_" + name].extend(vals.tolist())
        # Compare common original features under the native 04/05/06 candidate distributions.
        if feature_probes < ctx.cfg["equivalence_queries"]:
            feature_probes += 1
            legacy = ctx.engine.legacy
            legacy_lists = legacy.lists(q, ctx.mode, ctx.depth05, old.get(q.user))
            original5 = legacy.pool(q, legacy_lists, ctx.spec05["method"], ctx.depth05)
            for label, candidates in (("04", ctx.engine.base.candidates(q)), ("05", original5), ("06", ids)):
                frame = ctx.engine.base.features(q, candidates)
                for column in frame:
                    probe["shared_" + label + "_" + column].extend(frame[column].tolist())
        for k in ctx.cfg["diagnostic_budgets"]:
            pool, sources, _, _ = ctx.engine.pool(q, {**ctx.spec, "k": k}, histories.get(q.user))
            frame = ctx.features.original.values(q, pool, sources, histories.get(q.user))
            prediction = score06(ctx.engine, ctx.models["06"], q, pool, frame)
            recs = ctx.engine.base.sort(pool, prediction, 20)
            budget_metrics[k].append(dict(**retrieval_quality(pool, q.relevant),
                                          ndcg10=quality(recs, q.relevant)["ndcg10"],
                                          unlabeled_top10=10 - len(set(recs[:10]) & q.relevant)))
    oracle = np.mean([row["oracle_ndcg10"] for row in rank_rows])
    cold_counts = {key: sum(row[key] for row in rank_rows)
                   for key in ("cold_retrieved", "cold_top10", "cold_targets")}
    diagnostics = dict(queries=len(groups), diagnostic_queries=len(rank_rows),
                       group_sizes=summary([len(g.ids) for g in groups]),
                       retrieved_positives=sum(int(g.y.sum()) for g in groups),
                       unlabeled=sum(int((g.y == 0).sum()) for g in groups),
                       zero_positive_queries=sum(not g.y.any() for g in groups), cold_counts=cold_counts,
                       positive_group_counts=summary([g.y.sum() for g in groups]),
                       injected_training_only=sum(len(g.ids) - g.natural for g in injected),
                       distributions={name: summary(v) for name, v in probe.items()},
                       score_distributions={name: summary(v) for name, v in flags.items()},
                       source_counts={key: dict(zip(("mean_size", "mean_hits", "mean_recall"), np.mean(v, axis=0).tolist()))
                                      for key, v in source_counts.items()},
                       top_fraction={name: {str(k): float(np.mean(np.asarray(probe["rank_" + name]) <= k))
                                            if probe["rank_" + name] else None for k in (10, 20, 50, 100)}
                                     for name in ("before", "after")},
                       oracle=float(oracle), efficiency=float(np.mean([row["ndcg10"] for row in rank_rows]) / oracle)
                       if oracle else None, rows=rank_rows,
                       budgets={str(k): {key: float(np.mean([row[key] for row in v])) for key in v[0]}
                                for k, v in budget_metrics.items()})
    return groups, injected, previous_pools, diagnostics


def request(ctx, name, q, history, old, shared=None):
    """Shared pools for quality only. Direct measurement always passes shared=None."""
    start = perf_counter()
    validate_query(q, len(ctx.engine.ids))
    source, method = name.split("/")
    base = ctx.engine.base
    if shared is not None and source in shared:
        ids, lists = shared[source]
    else:
        if source == "04":
            ids, lists = base.candidates(q), None
        else:
            ids, lists, _, _ = ctx.engine.pool(q, ctx.spec, history)
        if shared is not None:
            shared[source] = ids, lists
    timing = dict(retrieval=elapsed(start), features1=0., ranking1=0., features2=0., ranking2=0.)
    selected = ids
    if not len(ids):
        return ids, ids, ids, {**timing, "total": elapsed(start)}
    begin = perf_counter()
    if method in {"original05", "fast05"}:
        fast = method == "fast05"
        if shared is None:
            _, scores, _, profile = frozen05(ctx, q, ids, old, fast)
            timing["ranking2"] = profile["prediction"]
            timing["features2"] = elapsed(begin) - timing["ranking2"]
        else:
            if method not in shared:
                shared[method] = legacy_sources(ctx.engine, q, ctx.mode, ctx.depth05, old, fast)[:2]
            old_lists, co = shared[method]
            model = ctx.models["05"]
            if fast:
                frame = ctx.legacy.matrix(q, ids, old_lists, old, co, model.feature_name())
                if q.user is not None and not q.anchors and q.user not in ctx.engine.factors.user_rows:
                    scores = base.fallback(ids)
                else:
                    scores = model.predict(frame, num_threads=1)
            else:
                scores = optimized_scores(ctx.engine.legacy, model, q, ids, old_lists, old)
    elif method == "04":
        frame = base.features(q, ids)
        timing["features2"] = elapsed(begin)
        begin = perf_counter()
        scores = base.model_scores(ctx.models["04"], q, ids, frame)
        timing["ranking2"] = elapsed(begin)
    elif method == "06":
        frame = ctx.features.original.values(q, ids, lists, history)
        timing["features2"] = elapsed(begin)
        begin = perf_counter()
        scores = score06(ctx.engine, ctx.models["06"], q, ids, frame)
        timing["ranking2"] = elapsed(begin)
    elif method == "popularity":
        scores = base.fallback(ids)
    else:
        light = ctx.features.light(q, ids, lists, history)
        timing["features1"] = elapsed(begin)
        if method.startswith("stage2_"):
            begin = perf_counter()
            selected = order(ctx, q, ids, predict(ctx.first, light), int(method.split("_")[-1]))
            sort = np.argsort(ids)
            light = light[sort[np.searchsorted(ids[sort], selected)]]
            timing["ranking1"] = elapsed(begin)
        begin = perf_counter()
        if method == "light":
            scores = predict(ctx.models[method], light)
            timing["ranking1"] = elapsed(begin)
        else:
            if shared is not None and selected is ids and "rich" in shared:
                rich = shared["rich"]
            else:
                rich = ctx.features.rich(q, selected, light, history)
                if shared is not None and selected is ids:
                    shared["rich"] = rich
            timing["features2"] = elapsed(begin)
            begin = perf_counter()
            scores = predict(ctx.models["single" if method == "content_fallback" else method], rich)
            if method == "content_fallback":
                # Within the cold cohort, preserve its score distribution and order by content.
                candidates = np.flatnonzero((rich[:, INDEX["cold"]] > 0) & np.isfinite(rich[:, INDEX["content_score"]]))
                positions = candidates[np.argsort(rich[candidates, INDEX["content_score"]], kind="stable")]
                scores[positions] = np.sort(scores[candidates])
            timing["ranking2"] = elapsed(begin)
        if q.user is not None and not q.anchors and q.user not in ctx.engine.factors.user_rows:
            scores = base.fallback(selected)
    begin = perf_counter()
    ranked = base.sort(selected, scores, 20)
    timing["ranking2"] += elapsed(begin)
    timing["total"] = elapsed(start)
    return ranked, ids, selected, timing


def record(ctx, q, i, ranked, ids, selected):
    if (len(np.unique(ids)) != len(ids) or not eligible(ids, q, ctx.engine.release).all() or
            not np.isin(ranked, selected).all() or not np.isin(selected, ids).all() or len(set(ranked)) != len(ranked)):
        raise ValueError("Invalid retrieval, shortlist or ranking IDs.")
    stats = quality(ranked, q.relevant)
    full, short = retrieval_quality(ids, q.relevant), retrieval_quality(selected, q.relevant)
    retrieved = len(q.relevant) - full["missing_relevant"]
    lost = short["missing_relevant"] - full["missing_relevant"]
    slices = {label: stats for label in ctx.cohort.query_slices(q)}
    if q.user is not None and not q.history_size:
        slices["no_history_fallback"] = stats
    if q.anchors:
        anchor = q.anchors[0]
        for name, mask in ctx.cohort.catalogue_group.items():
            if mask[anchor]:
                slices["anchor_" + name] = stats
        if not ctx.engine.has_overview[anchor]:
            slices["anchor_missing_overview"] = stats
        slices["language_" + str(ctx.engine.langs[anchor])] = stats
    targets = ctx.cohort.target_slices(q.relevant)
    for name, mask in ctx.segments.items():
        targets[name] = frozenset(movie for movie in q.relevant if mask[movie])
    for key, target in targets.items():
        if target:
            slices[key] = quality(ranked, target)
    cold = targets.get("cold_movie_targets", ())
    top = ranked[:10]
    return dict(query=i, query_key=int(q.key), **stats, **full, slices=slices, recommended_ids=ranked.tolist(),
                shortlist_recall=short["candidate_recall"], shortlist_oracle=short["oracle_ndcg10"],
                lost=lost, retrieved=retrieved, cold_relevant=len(cold), cold_retrieved=len(set(ids).intersection(cold)),
                cold_hits=len(set(top).intersection(cold)), cold_slots=int(ctx.cohort.cold[top].sum()),
                novelty=float(ctx.features.original.novelty[top].mean()) if len(top) else None,
                popularity=float(ctx.legacy.pop[top].mean()) if len(top) else None,
                diversity=ctx.cohort.diversity(top), cross_source=ctx.cohort.cross_source_count(q, top))


def benchmark(ctx, name, queries, hist, old):
    timings, warm, misses = [], [], []
    cache = RequestCache(ctx.cfg["cache_entries"])
    with memory_sample() as memory:
        for q in queries:
            history = hist.get(q.user)
            def run():
                return request(ctx, name, q, history, old.get(q.user))
            begin = perf_counter()
            result = run()
            timings.append({**result[3], "total": elapsed(begin)})
            begin = perf_counter()
            cached, hit = cache.get(q, history, run)
            misses.append(elapsed(begin))
            if hit or not np.array_equal(cached[0], result[0]):
                raise ValueError("Unexpected cache hit or nondeterministic ranking.")
            begin = perf_counter()
            cached, hit = cache.get(q, history, run)
            warm.append(elapsed(begin))
            if not hit or not np.array_equal(cached[0], result[0]):
                raise ValueError("Cache replay mismatch.")
    return dict(queries=len(queries), memory=memory, warm=percentiles(warm), miss=percentiles(misses),
                uncached_qps=1000 / np.mean([row["total"] for row in timings]), warm_qps=1000 / np.mean(warm),
                **{key: percentiles([row[key] for row in timings]) for key in timings[0]})


def compare(ctx, rows, control):
    difference = np.array([a["ndcg10"] - b["ndcg10"] for a, b in zip(rows, control, strict=True)])
    wins, losses = int((difference > 1e-12).sum()), int((difference < -1e-12).sum())
    base = np.mean([row["ndcg10"] for row in control])
    return dict(wins=wins, losses=losses, ties=len(rows) - wins - losses,
                relative=float(difference.mean() / base) if base else None,
                sign_test_p=float(binomtest(wins, wins + losses).pvalue) if wins + losses else 1.,
                **{key: paired_bootstrap(rows, control, ctx.cfg["seed"], ctx.cfg["bootstrap_draws"], key)
                   for key in ("ndcg10", "recall10", "candidate_recall")})


def evaluation(ctx, methods, data, split, folder):
    import pandas as pd
    queries, histories, old, _ = data
    rows = {name: [] for name in methods}
    for i, q in enumerate(tqdm(queries, desc=f"{ctx.mode} {split} paired scoring")):
        shared = {}
        for name in methods:
            ranked, ids, selected, _ = request(ctx, name, q, histories.get(q.user), old.get(q.user), shared)
            rows[name].append(record(ctx, q, i, ranked, ids, selected))
    raw, summaries, comparisons, latency = [], {}, {}, {}
    probe = stratified(queries, ctx.cfg["latency_queries"], ctx.cfg["seed"] + 17)
    for name, records in tqdm(rows.items(), desc=f"{ctx.mode} {split} direct latency"):
        latency[name] = benchmark(ctx, name, probe, histories, old)
        # Use the existing aggregation for quality and segments. Serving timing is measured independently.
        fields = ("retrieval_ms", "fusion_ms", "candidate_ms", "features_ms", "ranking_ms", "total_ms")
        aggregate = summarize([{**r, **dict.fromkeys(fields, 0.)} for r in records], ctx.cohort)
        aggregate.pop("latency")
        for key in ("shortlist_recall", "shortlist_oracle", "cold_slots"):
            aggregate[key] = float(np.mean([r[key] for r in records]))
        for key in ("retrieved", "lost", "cold_hits", "cold_retrieved", "cold_relevant"):
            aggregate[key] = int(sum(r[key] for r in records))
        aggregate["retention"] = 1 - aggregate["lost"] / aggregate["retrieved"] if aggregate["retrieved"] else None
        aggregate["efficiency"] = aggregate["ndcg10"] / aggregate["oracle_ndcg10"] if aggregate["oracle_ndcg10"] else None
        aggregate["p95"] = latency[name]["total"]["p95_ms"]
        summaries[name] = aggregate
        comparisons[name] = {control: compare(ctx, records, rows[control]) for control in ("04/04", "06/06")}
        for label, item in aggregate["slices"].items():
            subset = [r["slices"][label] for r in records if label in r["slices"]]
            if len(subset) >= 30:
                values = np.array([r["ndcg10"] for r in subset])
                item["mean_se"] = float(values.std(ddof=1) / np.sqrt(len(values)))
                item["approx_ci95"] = [float(values.mean() + z * item["mean_se"]) for z in (-1.96, 1.96)]
        raw.extend({**r, "method": name, "slices": list(r["slices"])} for r in records)
    pd.DataFrame(raw).to_parquet(folder / f"{ctx.mode}_{split}_queries.parquet", index=False, compression="zstd")
    return dict(metrics=summaries, comparisons=comparisons, latency=latency)


def functional(ctx, name):
    base = ctx.engine.base
    result = {}
    for label, mask in {"tmdb_only": base.in_tmdb & ~base.in_movielens,
                        "movielens_only": base.in_movielens & ~base.in_tmdb,
                        "cold": ctx.cohort.cold, "indian": ctx.segments["indian_targets"],
                        "missing": ~ctx.engine.has_overview}.items():
        keys = np.flatnonzero(mask)
        indexes = np.linspace(0, len(keys) - 1, min(len(keys), ctx.cfg["functional_queries"]), dtype=int)
        examples = []
        for movie in keys[indexes]:
            q = Query(int(movie), (int(movie),), user=-1 if ctx.mode == "personal" else None)
            top = request(ctx, name, q, None, None)[0]
            examples.append(dict(anchor=int(movie), ids=top.tolist(), valid=bool(len(top) and movie not in top),
                                 has_tmdb=bool(base.in_tmdb[top].any()), has_movielens=bool(base.in_movielens[top].any())))
        result[label] = examples
    if ctx.mode == "personal":
        q = Query(-1, user=-1)
        top = request(ctx, name, q, None, None)[0]
        result["new_user"] = bool(len(top) and np.array_equal(top, base.factors.popularity(q, len(top))))
    result["valid"] = (all(ex["valid"] for samples in result.values() if isinstance(samples, list) for ex in samples)
                       and result.get("new_user", True) and all(not result[key] or any(row[flag] for row in result[key])
                       for key, flag in (("tmdb_only", "has_movielens"), ("movielens_only", "has_tmdb"))))
    return result
