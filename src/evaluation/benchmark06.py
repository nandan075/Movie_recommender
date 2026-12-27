"""Budget-controlled retrieval and paired end-to-end ranking benchmarks."""
import time

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.evaluation.ann06 import percentiles
from src.evaluation.optimization_metrics import (memory_sample, paired_bootstrap, quality, retrieval_quality,
                                                  retrieval_summary, source_analysis)
from src.evaluation.protocol import eligible
from src.ranking.optimized_ranker import candidate_features, optimized_scores
from src.ranking.optimized_retrieval import SourceLists
from src.ranking.ranker06 import score06
from src.ranking.retrieval06 import METHODS, PORTFOLIOS, SOURCE_WEIGHT, RequestCache, allocations


PAIRS = (("04", "04"), ("04", "05"), ("05", "05"), ("06", "04"), ("06", "05"), ("06", "06"))


def stratified(queries, size, seed):
    if size >= len(queries):
        return queries
    if size < 1:
        raise ValueError("Sample size must be positive.")
    # Stable proportional strata preserve query support for light and active users.
    groups = {}
    for i, query in enumerate(queries):
        name = "movie" if query.user is None else ("none" if query.history_size == 0 else
               "sparse" if query.history_size < 5 else "active" if query.history_size < 20 else "heavy")
        groups.setdefault(name, []).append(i)
    rng = np.random.default_rng(seed)
    rows, used = [], 0
    for i, members in enumerate(groups.values()):
        count = size - used if i == len(groups) - 1 else min(
            size - used, len(members), round(size * len(members) / len(queries)))
        rows.extend(rng.choice(members, min(count, len(members)), replace=False).tolist())
        used = len(rows)
    if used < size:
        remaining = np.setdiff1d(np.arange(len(queries)), rows)
        rows.extend(rng.choice(remaining, size - used, replace=False).tolist())
    return [queries[i] for i in sorted(rows)]


def specs(mode, config):
    for name, sources in PORTFOLIOS.items():
        if mode == "movie":
            sources = tuple(n for n in sources if n not in {"mf_user", "profile", "recent_cf"})
        for k in config["candidate_budgets"]:
            for method in METHODS:
                yield dict(name=f"{name}_{method}_{k}", sources=list(sources), portfolio=name, method=method,
                           k=k, depth_fraction=1., weight_power=1., rrf_constant=60)
        for quarter in config["fusion_variants"]:
            k = config["parameter_probe_k"]
            yield dict(name=f"{name}_weighted_rrf_{k}_{quarter['name']}", sources=list(sources),
                       portfolio=name, k=k, method="weighted_rrf", **{key: value for key, value in quarter.items()
                                                                      if key != "name"})


def pareto(rows):
    return [row["name"] for row in rows if not any(
        other["p95_ms"] <= row["p95_ms"] and other["candidate_recall"] >= row["candidate_recall"] and
        (other["p95_ms"] < row["p95_ms"] or other["candidate_recall"] > row["candidate_recall"])
        for other in rows)]


def screen(engine, mode, queries, histories, cohort, old04, old05, config):
    configurations = list(specs(mode, config))
    names = tuple(name for name in SOURCE_WEIGHT if mode == "personal" or name not in
                  {"profile", "mf_user", "recent_cf"})
    cache, batch_calls, raw = {}, 0, []
    depths = {k: set(names) for k in config["candidate_budgets"]}
    for spec in configurations:
        for name, depth in allocations(spec).items():
            depths.setdefault(depth, set()).add(name)
    started = time.perf_counter()
    for depth, requested in sorted(depths.items()):
        results = []
        allocation = {name: depth for name in names if name in requested}
        for left in tqdm(range(0, len(queries), config["screen_batch_size"]), desc=f"{mode} source depth {depth}"):
            batch, calls = engine.screening_batch(queries[left:left + config["screen_batch_size"]], allocation, histories)
            results.extend(batch)
            batch_calls += calls
        cache[depth] = results
    cache_seconds = time.perf_counter() - started
    sampled = stratified(queries, min(config["screen_latency_queries"], len(queries)), config["seed"] + 1)
    by_budget = {}
    for k in config["candidate_budgets"]:
        overlap, _ = source_analysis([(item, 0.) for item in cache[k]], queries, k, names, cohort)
        by_budget[str(k)] = overlap

    def measure(spec, direct, candidates, category):
        summary = retrieval_summary(queries, candidates, cohort)
        raw.extend({"configuration": spec["name"], "query": i, **retrieval_quality(ids, query.relevant)}
                   for i, (query, ids) in enumerate(zip(queries, candidates, strict=True)))
        timings = []
        with memory_sample() as memory:
            for query in sampled:
                start = time.perf_counter()
                direct(query)
                timings.append((time.perf_counter() - start) * 1000)
        return {**spec, "category": category, "actual_source_budgets":
                allocations(spec) if category != "control" else spec["actual_source_budgets"],
                "measured_queries": len(sampled), **summary, **memory, **percentiles(timings)}

    result = []
    for k in config["candidate_budgets"]:
        for name in names:
            spec = dict(name=f"{name}_{k}", sources=[name], k=k, depth_fraction=1., method="single")
            direct = lambda query: engine.lists(query, {name: k}, histories.get(query.user))
            result.append(measure(spec, direct, [item[name] for item in cache[k]], "source"))
    for spec in tqdm(configurations, desc=f"{mode} fusion configurations"):
        direct = lambda query: engine.pool(query, spec, histories.get(query.user))
        allocation = allocations(spec)
        pools = []
        for i, query in enumerate(queries):
            combined = SourceLists({name: (cache[depth][i][name], cache[depth][i].scores[name])
                                    for name, depth in allocation.items()})
            pools.append(engine.pool(query, spec, histories.get(query.user), combined)[0])
        result.append(measure(spec, direct, pools, "hybrid"))
    for name, callback, depth04 in (("notebook4", old04, engine.base.config["candidates_per_source"]),
                                    ("notebook5", old05, config["legacy05_budget"])):
        spec = dict(name=name, method=name, k=None if name == "notebook4" else depth04,
                    sources=[], actual_source_budgets={"per_source": depth04})
        result.append(measure(spec, callback, [callback(query) for query in queries], "control"))
    frontier = pareto(result)
    hybrids = [item for item in result if item["category"] == "hybrid"]
    qualifying = [item for item in hybrids if item["p95_ms"] <= config["retrieval_budget_ms"]]
    # A small nonzero timing band avoids interpreting submillisecond noise as an optimization.
    candidate = qualifying or [item for item in hybrids if item["p95_ms"] <=
                               min(row["p95_ms"] for row in hybrids) + config["latency_band_ms"]]
    ordered = sorted(candidate, key=lambda row: (-row["oracle_ndcg10"], -row["candidate_recall"], row["k"], row["name"]))
    shortlist = [next(spec for spec in configurations if spec["name"] == item["name"])
                 for item in ordered[:config["shortlist"]]]
    return result, by_budget, frontier, shortlist, raw, {"cache_generation_s": cache_seconds, "queries": len(queries),
                "collaborative_batched_calls": batch_calls, "batch_size": config["screen_batch_size"]}


class Pipelines:
    def __init__(self, engine, builder, legacy_spec, model04, model05, model06=None):
        self.engine, self.base, self.legacy = engine, engine.base, engine.legacy
        self.builder, self.spec05 = builder, legacy_spec
        self.models = {"04": model04, "05": model05, "06": model06}

    def retrieve(self, source, query, history, old_history, spec):
        if source == "06":
            return self.engine.pool(query, spec, history)
        start = time.perf_counter()
        if source == "04":
            ids = self.base.candidates(query)
            return ids, None, (time.perf_counter() - start) * 1000, 0.
        k = self.spec05["k"]
        mode = "movie" if query.user is None else "personal"
        lists = self.legacy.lists(query, mode, k, old_history)
        middle = time.perf_counter()
        ids = self.legacy.pool(query, lists, self.spec05["method"], k)
        return ids, lists, (middle - start) * 1000, (time.perf_counter() - middle) * 1000

    def features(self, stage, query, ids, lists, history, old_history, lists05):
        if stage == "04":
            return self.base.features(query, ids)
        if stage == "05":
            # The source and depth semantics come from the 05 training schema even on 04/06 pools.
            return candidate_features(self.legacy, query, ids, lists05, old_history)
        return self.builder.values(query, ids, lists, history)

    def rank(self, stage, query, ids, lists, history, old_history, features, lists05):
        model = self.models[stage]
        if stage == "04":
            score = self.base.model_scores(model, query, ids, features)
        elif stage == "05":
            score = optimized_scores(self.legacy, model, query, ids, lists05, old_history, frame=features)
        else:
            score = score06(self.engine, model, query, ids, features)
        return self.base.sort(ids, score, 20)

    def request(self, pair, query, history, old_history, spec):
        source, ranker = pair
        start = time.perf_counter()
        ids, lists, retrieval_ms, fusion_ms = self.retrieve(source, query, history, old_history, spec)
        feature_start = time.perf_counter()
        lists05 = lists if source == "05" else None
        if ranker == "05" and lists05 is None:
            mode = "movie" if query.user is None else "personal"
            lists05 = self.legacy.lists(query, mode, self.spec05["k"], old_history)
        frame = self.features(ranker, query, ids, lists, history, old_history, lists05)
        rank_start = time.perf_counter()
        ranked = self.rank(ranker, query, ids, lists, history, old_history, frame, lists05)
        end = time.perf_counter()
        return ranked, ids, dict(retrieval_ms=retrieval_ms, fusion_ms=fusion_ms,
                                 candidate_ms=retrieval_ms + fusion_ms,
                                 features_ms=(rank_start - feature_start) * 1000,
                                 ranking_ms=(end - rank_start) * 1000, total_ms=(end - start) * 1000)


def evaluate(pipeline, pairs, queries, histories, histories05, spec, cohort, matched=False):
    results = {f"{source}+{ranker}": [] for source, ranker in pairs}
    if matched:
        results["06+06_matched04" if pipeline.models["06"] else "06+04_matched04"] = []
    built = sorted({source for source, _ in pairs})
    for i, query in enumerate(tqdm(queries, desc="Paired reranking evaluation")):
        history, old_history = histories.get(query.user), histories05.get(query.user)
        pools = {source: pipeline.retrieve(source, query, history, old_history, spec) for source in built}
        extra05_ms = 0.
        lists05 = pools["05"][1] if "05" in pools else None
        if any(ranker == "05" and source != "05" for source, ranker in pairs):
            if lists05 is not None:
                extra05_ms = pools["05"][2]
            else:
                start = time.perf_counter()
                mode = "movie" if query.user is None else "personal"
                lists05 = pipeline.legacy.lists(query, mode, pipeline.spec05["k"], old_history)
                extra05_ms = (time.perf_counter() - start) * 1000

        def score(source, ranker, pool, suffix=""):
            ids, lists, retrieval_ms, fusion_ms = pool
            retrieve_feature = extra05_ms if ranker == "05" and source != "05" else 0.
            begin = time.perf_counter()
            frame = pipeline.features(ranker, query, ids, lists, history, old_history, lists05)
            rank_start = time.perf_counter()
            ranked = pipeline.rank(ranker, query, ids, lists, history, old_history, frame, lists05)
            rank_ms = (time.perf_counter() - rank_start) * 1000
            feature_ms = (rank_start - begin) * 1000 + retrieve_feature
            if (len(set(ids)) != len(ids) or not eligible(ids, query, pipeline.engine.release).all()
                    or not np.isin(ranked, ids).all() or len(set(ranked)) != len(ranked)):
                raise ValueError("Candidate or recommendation invariant failed.")
            values = quality(ranked, query.relevant)
            labels = {name: values for name in cohort.query_slices(query)}
            for label, target in cohort.target_slices(query.relevant).items():
                if target:
                    labels[label] = quality(ranked, target)
            if query.anchors:
                anchor = query.anchors[0]
                for name, mask in cohort.catalogue_group.items():
                    if mask[anchor]:
                        labels[f"anchor_{name}"] = values
                if not pipeline.engine.has_overview[anchor]:
                    labels["anchor_missing_overview"] = values
                if pipeline.engine.catalogue.is_indian.iat[anchor]:
                    labels["anchor_indian"] = values
            indian = pipeline.engine.catalogue.is_indian.to_numpy()
            indian_targets = frozenset(movie for movie in query.relevant if indian[movie])
            if indian_targets:
                labels["indian_targets"] = quality(ranked, indian_targets)
            results[f"{source}+{ranker}{suffix}"].append(dict(query=i, **values,
                **retrieval_quality(ids, query.relevant), slices=labels, recommended_ids=ranked.tolist(),
                retrieval_ms=retrieval_ms, fusion_ms=fusion_ms, candidate_ms=retrieval_ms + fusion_ms,
                features_ms=feature_ms, ranking_ms=rank_ms,
                total_ms=retrieval_ms + fusion_ms + feature_ms + rank_ms,
                novelty=float(pipeline.builder.novelty[ranked[:10]].mean()) if len(ranked) else None,
                popularity=float(pipeline.builder.log_popularity[ranked[:10]].mean()) if len(ranked) else None,
                diversity=cohort.diversity(ranked[:10]), cross_source=cohort.cross_source_count(query, ranked[:10])))

        for source, ranker in pairs:
            score(source, ranker, pools[source])
        if matched:
            matched_spec = {**spec, "k": len(pools["04"][0])}
            chosen = "06" if pipeline.models["06"] is not None else "04"
            score("06", chosen, pipeline.retrieve("06", query, history, old_history, matched_spec), "_matched04")
    return results


def summarize(rows, cohort):
    table = pd.DataFrame(rows)
    seen = np.zeros(len(cohort.cold), dtype=bool)
    slices = {}
    for row in rows:
        seen[row["recommended_ids"]] = True
        for name, metrics in row["slices"].items():
            slices.setdefault(name, []).append(metrics)
    cross = table.cross_source.dropna()
    return {"queries": len(rows),
            **{key: float(table[key].mean()) for key in (*quality(EMPTY_IDS, {0}), "candidate_recall",
                                                        "candidate_size", "candidate_hit", "oracle_ndcg10")},
            **{key: float(table[key].mean()) if table[key].notna().any() else None
               for key in ("novelty", "popularity", "diversity")},
            "coverage": float(seen.mean()), "catalogue_segments": cohort.coverage(seen),
            "cross_source_queries": len(cross), "cross_source_hit_rate": float((cross > 0).mean()) if len(cross) else None,
            "slices": {name: {"queries": len(values), **{key: float(np.mean([row[key] for row in values]))
                                                        for key in ("ndcg10", "recall10", "hit10")}}
                       for name, values in slices.items()},
            "latency": {key: percentiles(table[key]) for key in
                        ("retrieval_ms", "fusion_ms", "candidate_ms", "features_ms", "ranking_ms", "total_ms")}}


EMPTY_IDS = np.empty(0, np.int32)


def latency_requests(pipeline, pair, queries, histories, histories05, spec, config):
    direct, misses, warm, feature_checks = [], [], [], []
    cache = RequestCache(config["cache_entries"])
    with memory_sample() as memory:
        for query in queries:
            history, old = histories.get(query.user), histories05.get(query.user)
            request = lambda: pipeline.request(pair, query, history, old, spec)
            result = request()
            direct.append(result[2])
            start = time.perf_counter()
            cached, hit = cache.get(query, history, request)
            misses.append((time.perf_counter() - start) * 1000)
            if hit or not np.array_equal(result[0], cached[0]):
                raise ValueError("Cache-miss output differs from uncached inference.")
            start = time.perf_counter()
            cached, hit = cache.get(query, history, request)
            warm.append((time.perf_counter() - start) * 1000)
            if not hit or not np.array_equal(result[0], cached[0]):
                raise ValueError("Warm-cache output differs from uncached inference.")
            if pair[0] == "06" and len(feature_checks) < config["feature_probe_queries"]:
                ids, lists, _, _ = pipeline.engine.pool(query, spec, history)
                start = time.perf_counter()
                fast = pipeline.builder.values(query, ids, lists, history)
                fast_ms = (time.perf_counter() - start) * 1000
                start = time.perf_counter()
                scalar = pipeline.builder.values(query, ids, lists, history, vectorized=False)
                scalar_ms = (time.perf_counter() - start) * 1000
                if not np.allclose(fast, scalar, equal_nan=True, atol=2e-6, rtol=1e-6):
                    raise ValueError("Scalar and vectorized feature outputs differ.")
                feature_checks.append((fast_ms, scalar_ms))
    totals = [item["total_ms"] for item in direct]
    return {"queries": len(direct), "budget": spec["k"] if pair[0] == "06" else
            pipeline.spec05["k"] if pair[0] == "05" else None,
            "components": {key: percentiles([item[key] for item in direct]) for key in direct[0]},
            "cache_miss": percentiles(misses), "warm_cache": percentiles(warm),
            "uncached_qps": len(totals) * 1000 / max(sum(totals), 1e-12),
            "warm_cache_qps": len(warm) * 1000 / max(sum(warm), 1e-12),
            "feature_ablation": {"queries": len(feature_checks),
                                 "vectorized": percentiles([row[0] for row in feature_checks]),
                                 "scalar": percentiles([row[1] for row in feature_checks])},
            "memory": memory}


def paired_report(rows, seed, draws):
    pairs = {f"{name}_vs_{control}": (name, control) for control in ("04+04", "06+04", "05+05")
             if control in rows for name in rows if name != control and
             (control == "04+04" or (control == "06+04" and name in {"06+05", "06+06"})
              or (control == "05+05" and name == "06+05"))}
    return {label: {metric: paired_bootstrap(rows[a], rows[b], seed, draws, key=metric)
                    for metric in ("ndcg10", "recall10", "candidate_recall")}
            for label, (a, b) in pairs.items()}
