"""Retrieval diagnostics, paired statistics and downloadable optimization figures."""
from contextlib import contextmanager
from collections import Counter
import threading
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import psutil

from src.evaluation.protocol import metrics_at
from src.ranking.optimized_retrieval import FUSIONS, SourceLists


def latency(values):
    return {f"p{p}_ms": float(np.percentile(values, p)) for p in (50, 95)}


@contextmanager
def memory_sample():
    """Sample process RSS across a benchmark, including native allocations."""
    process = psutil.Process()
    start = process.memory_info().rss
    result = {"peak": start}
    done = threading.Event()

    def sample():
        while not done.wait(0.005):
            result["peak"] = max(result["peak"], process.memory_info().rss)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    try:
        yield result
    finally:
        result["peak"] = max(result["peak"], process.memory_info().rss)
        done.set()
        thread.join()
        result["peak_rss_mib"] = result.pop("peak") / 2**20
        result["rss_growth_mib"] = result["peak_rss_mib"] - start / 2**20


class Cohorts:
    def __init__(self, engine):
        factors, base = engine.factors, engine.baseline
        self.counts = factors.counts
        self.cold = factors.movie_rows < 0
        self.users = factors.user_rows
        self.tmdb, self.ml = base.in_tmdb, base.in_movielens
        self.catalogue_group = {
            "tmdb_only": self.tmdb & ~self.ml, "movielens_only": self.ml & ~self.tmdb,
            "overlap": self.tmdb & self.ml, "without_base_interactions": self.counts == 0,
        }
        head = factors.popular[self.counts[factors.popular] > 0]
        head = head[:int(np.ceil(len(head) * 0.1))]
        self.head = np.zeros(len(self.counts), dtype=bool)
        self.head[head] = True
        self.tail = ~self.head & (self.counts > 0)
        self.catalogue_group.update(popular=self.head, long_tail=self.tail)
        self.genres = base.columns["genres"]
        self.metadata = base.normalized

    def query_slices(self, query):
        if query.user is None:
            return ["cold_movie" if self.cold[query.key] else "warm_movie"]
        n = query.history_size
        return ["cold_user" if query.user not in self.users else "known_user",
                "activity_0" if n == 0 else "activity_1_to_4" if n < 5 else
                "activity_5_to_19" if n < 20 else "activity_20_plus"]

    def target_slices(self, relevant):
        ids = np.fromiter(relevant, np.int32)
        return {name: frozenset(ids[mask[ids]]) for name, mask in
                (("popular_targets", self.head), ("long_tail_targets", self.tail),
                 ("cold_movie_targets", self.cold))}

    def diversity(self, ids):
        genres = [self.metadata(int(movie))["genres"] for movie in ids if len(self.genres[movie])]
        values = [1 - len(a & b) / len(a | b) for i, a in enumerate(genres) for b in genres[i + 1:]]
        return float(np.mean(values)) if values else None

    def coverage(self, seen):
        return {name: {"unique": int(np.count_nonzero(seen & mask)),
                       "fraction": float(np.count_nonzero(seen & mask) / mask.sum()) if mask.any() else None}
                for name, mask in self.catalogue_group.items()}

    def cross_source_count(self, query, ids):
        if query.user is not None or not query.anchors:
            return None
        anchor = query.anchors[0]
        if self.tmdb[anchor] == self.ml[anchor]:
            return None
        opposite = self.ml if self.tmdb[anchor] else self.tmdb
        return int(opposite[ids].sum())


def quality(ranked, relevant):
    values = {}
    for k in (5, 10, 20):
        p, r, ndcg, hit, rr = metrics_at(ranked, relevant, k)
        values.update({f"precision{k}": float(p), f"recall{k}": float(r), f"ndcg{k}": float(ndcg)})
        if k == 10:
            hits = np.isin(ranked[:10], list(relevant))
            average_precision = np.sum(hits * hits.cumsum() / np.arange(1, len(hits) + 1))
            values.update(hit10=float(hit), mrr10=float(rr),
                          map10=float(average_precision / min(10, len(relevant))))
    return values


def retrieval_quality(ids, relevant):
    hits = sum(int(movie) in relevant for movie in ids)
    discounts = 1 / np.log2(np.arange(2, 12))
    return {"candidate_size": len(ids), "candidate_recall": hits / len(relevant), "candidate_hit": int(hits > 0),
            "oracle_ndcg10": float(discounts[:hits].sum() / discounts[:len(relevant)].sum()),
            "missing_relevant": len(relevant) - hits}


def source_analysis(rows, queries, k, names, cohort):
    relevant_hits, pair_totals = [], {}
    counts = dict.fromkeys(names, 0)
    missed = Counter()
    for (lists, _), query in zip(rows, queries, strict=True):
        sets = {name: set(lists[name][:k].tolist()) for name in names}
        for index, a in enumerate(names):
            for b in names[index:]:
                total, n = pair_totals.get((a, b), (0., 0))
                union = sets[a] | sets[b]
                if union:
                    pair_totals[a, b] = (total + len(sets[a] & sets[b]) / len(union), n + 1)
        hits = {name: sets[name] & query.relevant for name in names}
        all_hits = set().union(*hits.values())
        missed.update(query.relevant - all_hits)
        per_item = {}
        for name, movies in hits.items():
            for movie in movies:
                per_item[movie] = name if movie not in per_item else None
        unique = {movie: name for movie, name in per_item.items() if name is not None}
        for name in unique.values():
            counts[name] += 1
        relevant_hits.append(unique)
    return {"mean_jaccard": {f"{a}/{b}": float(total / n) for (a, b), (total, n) in pair_totals.items()},
            "unique_relevant": counts, "relevant_missing_from_all_sources": missed.total(),
            "most_frequently_missed_movie_ids": [{"movie_id": int(movie), "queries": count}
                                                for movie, count in missed.most_common(20)],
            "missing_by_catalogue_group": {name: sum(count for movie, count in missed.items() if mask[movie])
                                           for name, mask in cohort.catalogue_group.items()}}, relevant_hits


def retrieval_summary(queries, pools, cohort, unique=None):
    records, slices, cross = [], {}, []
    seen = np.zeros(len(cohort.cold), dtype=bool)
    retained = {}
    for i, (query, ids) in enumerate(zip(queries, pools, strict=True)):
        seen[ids] = True
        stats = retrieval_quality(ids, query.relevant)
        records.append(stats)
        for label in cohort.query_slices(query):
            slices.setdefault(label, []).append(stats["candidate_recall"])
        for label, relevant in cohort.target_slices(query.relevant).items():
            if relevant:
                slices.setdefault(label, []).append(retrieval_quality(ids, relevant)["candidate_recall"])
        sites = cohort.cross_source_count(query, ids)
        if sites is not None:
            cross.append(sites)
        if unique is not None:
            for movie in ids:
                name = unique[i].get(int(movie))
                if name is not None:
                    retained[name] = retained.get(name, 0) + 1
    return {key: float(np.mean([record[key] for record in records])) for key in records[0]} | {
        "queries": len(records), "total_missing_relevant": sum(record["missing_relevant"] for record in records),
        "catalogue_coverage": float(seen.mean()), "coverage": cohort.coverage(seen),
        "slices": {name: {"queries": len(values), "candidate_recall": float(np.mean(values))}
                   for name, values in slices.items()},
        "cross_source": {"queries": len(cross), "hit_rate": float(np.mean(np.asarray(cross) > 0)) if cross else None},
        "unique_source_relevant_retained": retained,
    }


def direct_pool(engine, query, mode, method, k, history):
    if method not in FUSIONS:
        return engine.source(query, method, k, history)[0]
    return engine.pool(query, engine.lists(query, mode, k, history), method, k)


def sweep_retrieval(engine, mode, queries, cache, histories, cohort, config):
    names = engine.source_names(mode)
    results, overlap = [], {}
    indexes = np.linspace(0, len(queries) - 1, min(len(queries), config["latency_queries"]), dtype=np.int32)
    for k in config["candidate_sizes"]:
        print(f"{mode}: evaluating {k} candidates across {len(names) + len(FUSIONS)} methods", flush=True)
        overlap[str(k)], unique = source_analysis(cache, queries, k, names, cohort)
        for method in (*names, *FUSIONS):
            pools = [engine.pool(query, lists, method, k) if method in FUSIONS else lists[method][:k]
                     for query, (lists, _) in zip(queries, cache, strict=True)]
            result = retrieval_summary(queries, pools, cohort, unique)
            timings, candidate_bytes = [], []
            with memory_sample() as memory:
                for i in indexes:
                    query = queries[i]
                    start = time.perf_counter()
                    ids = direct_pool(engine, query, mode, method, k, histories.get(query.user))
                    timings.append((time.perf_counter() - start) * 1000)
                    candidate_bytes.append(ids.nbytes)
            results.append(dict(method=method, k=k, **result, latency=latency(timings), memory=memory,
                                measured_queries=len(timings), max_candidate_id_bytes=max(candidate_bytes)))
    return results, overlap


def leave_one_source_out(engine, queries, cached, spec, cohort):
    method, k = spec["method"], spec["k"]
    baseline = retrieval_summary(queries, [engine.pool(query, lists, method, k) for query, (lists, _) in
                                           zip(queries, cached, strict=True)], cohort)
    results = {"all_sources": baseline}
    for name in cached[0][0]:
        pools = []
        for query, (lists, _) in zip(queries, cached, strict=True):
            subset = SourceLists({key: (ids, lists.scores[key]) for key, ids in lists.items() if key != name})
            pools.append(engine.pool(query, subset, method, k))
        report = retrieval_summary(queries, pools, cohort)
        report["candidate_recall_delta"] = report["candidate_recall"] - baseline["candidate_recall"]
        results[f"without_{name}"] = report
    return results


def paired_bootstrap(a, b, seed, draws, key="ndcg10"):
    # Query identities and order match by construction. Embargo is handled upstream.
    delta = np.array([x[key] - y[key] for x, y in zip(a, b, strict=True)])
    if not len(delta):
        return None
    rng = np.random.default_rng(seed)
    averages = [float(delta[rng.integers(len(delta), size=len(delta))].mean()) for _ in range(draws)]
    return {"queries": len(delta), "draws": draws, "delta": float(delta.mean()),
            "ci95": [float(v) for v in np.percentile(averages, [2.5, 97.5])]}


def save_plots(path, sweep, benchmarks, overlap, models, selected):
    def finish(fig, name):
        fig.tight_layout()
        fig.savefig(path / f"{name}.png", dpi=150)
        plt.close(fig)

    def paired_axes():
        return plt.subplots(1, 2, figsize=(12, 4.5), squeeze=False)

    modes = ("movie", "personal")
    for x, name, label in (("k", "candidate_recall_by_size", "Candidate budget"),
                           ("p95_ms", "candidate_recall_by_latency", "Retrieval P95 (ms)")):
        fig, axes = paired_axes()
        for mode, ax in zip(modes, axes[0], strict=True):
            table = pd.DataFrame(sweep[mode]).assign(p95_ms=[row["latency"]["p95_ms"] for row in sweep[mode]])
            for method in table.method.unique():
                rows = table[table.method == method].sort_values(x)
                ax.plot(rows[x], rows.candidate_recall, marker=".", label=method)
            ax.set(title=mode.capitalize(), xlabel=label, ylabel="Validation candidate recall")
            if x == "p95_ms":
                ax.set_xscale("log")
        axes[0, 1].legend(fontsize=7, ncol=2)
        finish(fig, name)
    fig, axes = paired_axes()
    for mode, ax in zip(modes, axes[0], strict=True):
        rows = [row for row in sweep[mode] if row["k"] == selected[mode]["k"] and row["method"] not in FUSIONS]
        ax.barh([row["method"] for row in rows], [row["candidate_recall"] for row in rows])
        ax.set(title=mode.capitalize(), xlabel="Validation candidate recall")
    finish(fig, "individual_retrieval_sources")
    fig, axes = plt.subplots(1, 2, figsize=(13, 6))
    for mode, ax in zip(modes, axes, strict=True):
        matrix = overlap[mode][str(selected[mode]["k"])]["mean_jaccard"]
        keys = list(dict.fromkeys(key.split("/")[0] for key in matrix))
        values = [[matrix.get(f"{a}/{b}", matrix.get(f"{b}/{a}", np.nan)) for a in keys] for b in keys]
        ax.imshow(values, vmin=0, vmax=1, cmap="Blues")
        ax.set_xticks(range(len(keys)), keys, rotation=55, ha="right", fontsize=8)
        ax.set_yticks(range(len(keys)), keys, fontsize=8)
        ax.set_title(mode.capitalize())
    finish(fig, "candidate_source_overlap")
    for metric, name in (("ndcg10", "ndcg_comparison"), ("recall10", "recall_comparison")):
        fig, axes = plt.subplots(1, 2, figsize=(13, 6))
        for mode, ax in zip(modes, axes, strict=True):
            scores = benchmarks[mode]["native"]
            ax.barh(list(scores), [record["quality"][metric] for record in scores.values()])
            ax.set(title=mode.capitalize(), xlabel=f"Test {metric[:-2].upper()}@10")
        finish(fig, name)
    fig, axes = paired_axes()
    for mode, ax in zip(modes, axes[0], strict=True):
        scores = benchmarks[mode]["native"]
        for method in ("notebook4_lightgbm", "optimized_lightgbm", "optimized_matched"):
            row = scores[method]
            ax.scatter(row["end_to_end"]["p95_ms"], row["quality"]["ndcg10"], label=method)
        ax.set(title=mode.capitalize(), xlabel="End-to-end P95 (ms)", ylabel="Test NDCG@10")
    axes[0, 1].legend(fontsize=7)
    finish(fig, "accuracy_latency_tradeoff")
    fig, axes = paired_axes()
    for mode, ax in zip(modes, axes[0], strict=True):
        rows = benchmarks[mode]["native"]
        ax.bar(["Notebook 4 replay", "Notebook 5"], [rows[model]["quality"]["ndcg10"]
               for model in ("notebook4_lightgbm", "optimized_lightgbm")])
        ax.set(title=mode.capitalize(), ylabel="Test NDCG@10")
        ax.tick_params(axis="x", rotation=10)
    finish(fig, "notebook4_vs_notebook5")
    fig, axes = paired_axes()
    for mode, ax in zip(modes, axes[0], strict=True):
        scores = benchmarks[mode]["native"]
        for index, method in enumerate(("notebook4_lightgbm", "optimized_lightgbm")):
            slices = scores[method]["slices"]
            names = [name for name in slices if name.startswith("cold")]
            if names:
                ax.bar(np.arange(len(names)) + index * 0.32, [slices[name]["ndcg10"] for name in names],
                       width=0.32, label=method)
                ax.set_xticks(np.arange(len(names)) + 0.16, names, rotation=10, fontsize=8)
        ax.set(title=mode.capitalize(), ylabel="Test NDCG@10")
        if ax.has_data():
            ax.legend(fontsize=8)
    finish(fig, "cold_start_performance")
    for mode, model in models.items():
        fig, ax = plt.subplots(figsize=(7, 5))
        gains = model.feature_importance(importance_type="gain")
        order = gains.argsort()[-15:]
        ax.barh(np.asarray(model.feature_name())[order], gains[order])
        ax.set(xlabel="LightGBM gain", title=f"{mode.capitalize()} feature importance")
        finish(fig, f"{mode}_feature_importance")
