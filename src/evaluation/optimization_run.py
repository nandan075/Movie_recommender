"""Run Notebook 05 without changing the frozen Notebook 04 benchmark."""
from pathlib import Path
import shutil
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from tqdm.auto import tqdm

from src.artifacts import SPLITS, find_stage, read_json, require_same_run, run_stage, sha256, write_json
from src.evaluation.optimization_metrics import (Cohorts, latency, leave_one_source_out, memory_sample,
                                                  paired_bootstrap, quality, retrieval_quality, save_plots,
                                                  sweep_retrieval)
from src.evaluation.protocol import available, eligible, historical_queries
from src.models.content import Content
from src.models.factorization import Factors
from src.ranking.hybrid import FEATURES, Hybrid
from src.ranking.optimized_ranker import candidate_features, groups, optimized_scores, search_ranker
from src.ranking.optimized_retrieval import (FUSIONS, Retrieval, SourceLists, functional_queries,
                                             fuse, list_cache, profile_histories)


MODES = ("movie", "personal")
REQUIRED = {
    "01_preprocessing": ("catalogue.parquet", "preprocessing_report.json", "movielens_id_map.parquet",
                         "tmdb_id_map.parquet", *(f"{name}.parquet" for name in SPLITS)),
    "02_content": ("embeddings.npy", "embedding_movie_ids.npy", "semantic.faiss", "tfidf.npz", "encoder_config.json"),
    "03_mf": ("mf_factors.npz", "mf_metrics.json"),
    "04_hybrid": ("movie_lightgbm.txt", "personal_lightgbm.txt", "hybrid_metrics.json", "ranking_config.json"),
}


def upstream_inputs(config, work):
    stages = {}
    for name, required in REQUIRED.items():
        override = config["input_overrides"].get(name)
        roots = [Path(override)] if override else [Path(config["input_root"]), work / name]
        root, info = find_stage(name, required, roots, verify=True)
        stages[name] = (root, info)
        print(f"Verified {name} from {root}", flush=True)
    require_same_run(*(info for _, info in stages.values()))
    if stages["01_preprocessing"][1]["identity"]["smoke"] and not config["smoke"]:
        raise ValueError("A full optimization run requires full-mode upstream artifacts.")
    return stages


def check_inputs(stages, catalogue, windows):
    prep, origin = stages["01_preprocessing"]
    identity = origin["identity"]
    for field, name in (("catalogue", "catalogue.parquet"), ("preprocessing", "preprocessing_report.json")):
        expected = next(item["sha256"] for item in origin["artifacts"] if item["filename"] == name)
        if expected != identity[field]:
            raise ValueError(f"The preprocessing fingerprint does not match {name}.")
    for name, key, provenance in (("tmdb", "tmdb_id", "in_tmdb"), ("movielens", "movieId", "in_movielens")):
        mapping = pd.read_parquet(prep / f"{name}_id_map.parquet")
        ids = mapping.movie_id.to_numpy(dtype=np.int32)
        canonical_keys = mapping.loc[mapping.in_tmdb, key] if name == "tmdb" else mapping[key]
        if mapping[key].isna().any() or canonical_keys.duplicated().any() or np.any((ids < 0) | (ids >= len(catalogue))):
            raise ValueError(f"Invalid {name} mapping.")
        if name == "movielens" and not catalogue[provenance].to_numpy()[ids].all():
            raise ValueError("A MovieLens ID maps to a movie without MovieLens provenance.")
        if name == "tmdb":
            rows = catalogue.iloc[ids]
            if (not np.array_equal(rows[provenance].to_numpy(), mapping[provenance].to_numpy())
                    or not np.array_equal(rows.tmdb_id.to_numpy(), mapping.tmdb_id.to_numpy())):
                raise ValueError("The TMDB mapping disagrees with catalogue rows.")
    if any(windows[a]["last"] >= windows[b]["first"] for a, b in zip(SPLITS[:-1], SPLITS[1:], strict=True)):
        raise ValueError("Interaction windows must be strictly chronological.")
    fit = read_json(stages["03_mf"][0] / "mf_metrics.json")["fit"]
    if fit["base_train_end"] != windows["base_train"]["last"] or fit["base_dev_end"] != windows["base_dev"]["last"]:
        raise ValueError("MF artifacts do not match the base fitting and development windows.")
    cutoff = read_json(stages["02_content"][0] / "encoder_config.json")["tfidf_fit_cutoff"]
    if cutoff != windows["base_train"]["last"]:
        raise ValueError("The TF-IDF cutoff does not match the frozen base-training window.")


def load_queries(engine, prep, stage, mode, frozen_config, config):
    # Retain Notebook 04's exact sampling and labels. Subsample afterwards for smoke runs.
    previous = SPLITS[:2] if stage == "rank_train" else SPLITS[:3]
    queries = historical_queries(prep, previous, stage, mode, engine.baseline.catalogue, frozen_config)
    if config["smoke"] and len(queries) > config["smoke_queries"]:
        indexes = np.random.default_rng(config["seed"]).choice(len(queries), config["smoke_queries"], replace=False)
        queries = [queries[i] for i in sorted(indexes)]
    release = engine.release
    misses = 0
    for query in queries:
        relevant = np.fromiter(query.relevant, np.int32)
        misses += int((~eligible(relevant, query, release)).sum())
    histories = (profile_histories(prep, previous, queries, frozen_config, release, config["profile_history"])
                 if mode == "personal" else {})
    if any(not set(ids).issubset(set(query.seen)) or np.any(release[ids] > query.cutoff)
           for query in queries if query.user in histories for ids, _ in [histories[query.user]]):
        raise ValueError("A profile included an interaction outside the frozen query history.")
    print(f"{mode} {stage}: {len(queries)} queries, {misses} labels excluded by eligibility", flush=True)
    return queries, histories, misses


def choose_retrieval(rows, config):
    hybrid = [row for row in rows if row["method"] in FUSIONS and row["k"] <= config["max_production_candidates"]]
    within = [row for row in hybrid if row["latency"]["p95_ms"] <= config["retrieval_p95_budget_ms"]]
    ordered = sorted(within or hybrid, key=lambda row: (0 if within else row["latency"]["p95_ms"],
                                                        -row["oracle_ndcg10"], -row["candidate_recall"],
                                                        row["k"], row["method"]))
    if not ordered:
        raise ValueError("No evaluated hybrid candidate budget fits max_production_candidates.")
    short = [{key: row[key] for key in ("method", "k", "oracle_ndcg10", "candidate_recall", "latency")}
             for row in ordered[:3]]
    return {**short[0], "met_latency_budget": bool(within), "validation_shortlist": short}


def benchmark(engine, queries, histories, old_model, model, mode, spec, cohort):
    """Compare native pipelines and rerankers on one common set of movie IDs per query."""
    base = engine.baseline
    cap = spec["k"]
    records = {"native": {}, "common_pool": {}}
    for index, query in enumerate(tqdm(queries, desc=f"{mode} held-out benchmark")):
        history = histories.get(query.user)
        old_start = time.perf_counter()
        original = base.candidates(query)
        original_ms = (time.perf_counter() - old_start) * 1000
        depth = max(cap, len(original))
        lists, source_ms = {}, {}
        for name in engine.source_names(mode):
            start = time.perf_counter()
            lists[name] = engine.source(query, name, depth, history)
            source_ms[name] = (time.perf_counter() - start) * 1000
        # Pools of fused methods use the same source depth. Per-approach retrieval
        # time includes the source work that method would perform on this query.
        cached_depth_ms = sum(source_ms.values())
        lists = SourceLists(lists)
        lists_at_cap = lists.trimmed(cap)
        quality_cache = {}

        def record(scope, name, pool, ranked, retrieve_ms, rank_ms):
            ranked_key = tuple(ranked.tolist())
            if ranked_key not in quality_cache:
                stats = quality(ranked, query.relevant)
                labels = {label: stats for label in cohort.query_slices(query)}
                for label, relevant in cohort.target_slices(query.relevant).items():
                    if relevant:
                        labels[label] = quality(ranked, relevant)
                quality_cache[ranked_key] = stats, labels, cohort.diversity(ranked[:10])
            stats, labels, diversity = quality_cache[ranked_key]
            if len(ranked) and (len(np.unique(ranked)) != len(ranked)
                                or not eligible(ranked, query, engine.release).all()
                                or not np.isin(ranked, pool).all()):
                raise ValueError("A recommendation contained a duplicate, ineligible or unscored ID.")
            records[scope].setdefault(name, []).append(
                dict(query=index, **stats, **retrieval_quality(pool, query.relevant), slices=labels,
                     retrieval_ms=retrieve_ms, ranking_ms=rank_ms, total_ms=retrieve_ms + rank_ms,
                     diversity=diversity, cross_source=cohort.cross_source_count(query, ranked[:10]),
                     log_popularity=float(np.log1p(cohort.counts[ranked[:10]]).mean()) if len(ranked) else None,
                     long_tail_slots=int(cohort.tail[ranked[:10]].sum()), slots=min(10, len(ranked)),
                     recommended_ids=ranked[:20].tolist()))

        for name, ids in lists_at_cap.items():
            record("native", name, ids, ids[:20], source_ms[name], 0.)
        for method in ("weighted", "rrf"):
            start = time.perf_counter()
            ids = engine.pool(query, lists_at_cap, method, cap)
            record("native", method, ids, ids[:20], cached_depth_ms + (time.perf_counter() - start) * 1000, 0.)

        start = time.perf_counter()
        frame = base.features(query, original)
        scores = base.model_scores(old_model, query, original, frame)
        ranked = base.sort(original, scores, 20)
        record("native", "notebook4_lightgbm", original, ranked, original_ms, (time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        ranked = base.sort(original, base.fallback(original), 20)
        record("native", "notebook4_shared_popularity", original, ranked, original_ms,
               (time.perf_counter() - start) * 1000)

        for label, limit in (("optimized_lightgbm", cap), ("optimized_matched", len(original))):
            selected_lists = lists.trimmed(limit)
            start = time.perf_counter()
            pool = engine.pool(query, selected_lists, spec["method"], limit)
            retrieval_ms = cached_depth_ms + (time.perf_counter() - start) * 1000
            start = time.perf_counter()
            rich = candidate_features(engine, query, pool, selected_lists, history)
            feature_ms = (time.perf_counter() - start) * 1000
            start = time.perf_counter()
            scores = optimized_scores(engine, model, query, pool, selected_lists, history, frame=rich)
            ranked = base.sort(pool, scores, 20)
            rank_ms = feature_ms + (time.perf_counter() - start) * 1000
            record("native", label, pool, ranked, retrieval_ms, rank_ms)
            if label != "optimized_lightgbm":
                continue
            record("common_pool", "optimized_lightgbm", pool, ranked, retrieval_ms, rank_ms)
            start = time.perf_counter()
            legacy = base.features(query, pool)
            base_scores = base.baseline_scores(query, pool, legacy)
            baseline_ms = (time.perf_counter() - start) * 1000
            start = time.perf_counter()
            scores = base.model_scores(old_model, query, pool, legacy)
            old_on_new = base.sort(pool, scores, 20)
            record("common_pool", "notebook4_lightgbm", pool, old_on_new, retrieval_ms,
                   baseline_ms + (time.perf_counter() - start) * 1000)
            for method, scores in base_scores.items():
                start = time.perf_counter()
                ranked = base.sort(pool, scores, 20)
                record("common_pool", method, pool, ranked, retrieval_ms, baseline_ms + (time.perf_counter() - start) * 1000)
            for method in ("cooccurrence", "rrf", "user_profile"):
                if method == "user_profile" and mode != "personal":
                    continue
                start = time.perf_counter()
                if method == "rrf":
                    overlap_order = fuse(selected_lists, "rrf", cap)
                    rank_value = pd.Index(overlap_order).get_indexer(pool)
                    scores = np.where(rank_value >= 0, -rank_value, np.nan)
                elif method == "cooccurrence":
                    scores = rich.cooccurrence_similarity.to_numpy()
                else:
                    scores = rich.profile_cosine.to_numpy()
                ranked = base.sort(pool, scores, 20)
                record("common_pool", method, pool, ranked, retrieval_ms,
                       feature_ms + (time.perf_counter() - start) * 1000)
    return records


def summarize(rows, cohort):
    table = pd.DataFrame(rows)
    seen = np.zeros(len(cohort.cold), dtype=bool)
    for ids in table.recommended_ids:
        seen[ids] = True
    slices = {}
    for row in rows:
        for name, value in row["slices"].items():
            slices.setdefault(name, []).append(value)
    cross = table.cross_source.dropna()
    keys = list(quality(np.empty(0, dtype=np.int32), {0}))
    return {"queries": len(rows), "quality": {key: float(table[key].mean()) for key in keys},
            "candidate_recall": float(table.candidate_recall.mean()), "candidate_hit": float(table.candidate_hit.mean()),
            "candidate_size": float(table.candidate_size.mean()), "oracle_ndcg10": float(table.oracle_ndcg10.mean()),
            "catalogue_coverage": float(seen.mean()), "coverage_at_20": cohort.coverage(seen),
            "retrieval": latency(table.retrieval_ms), "ranking": latency(table.ranking_ms),
            "end_to_end": latency(table.total_ms), "diversity10": float(table.diversity.mean()) if table.diversity.notna().any() else None,
            "mean_log_popularity10": float(table.log_popularity.mean()) if table.log_popularity.notna().any() else None,
            "long_tail_slot_share10": float(table.long_tail_slots.sum() / max(table.slots.sum(), 1)),
            "cross_source_hit_rate10": float((cross > 0).mean()) if len(cross) else None,
            "cross_source_queries": len(cross),
            "slices": {label: {"queries": len(values),
                               **{key: float(np.mean([row[key] for row in values]))
                                  for key in ("ndcg10", "recall10", "hit10", "mrr10", "map10")}}
                       for label, values in slices.items()}}


def functional_checks(engine, selected, models):
    result = {}
    for category, queries in functional_queries(engine.baseline.catalogue, engine.factors.counts).items():
        records = []
        for query in queries:
            mode = "movie" if query.user is None else "personal"
            spec = selected[mode]
            lists = engine.lists(query, mode, spec["k"])
            ids = engine.pool(query, lists, spec["method"], spec["k"])
            scores = optimized_scores(engine, models[mode], query, ids, lists, None)
            ranked = engine.baseline.sort(ids, scores, 20)
            if (not len(ranked) or len(np.unique(ranked)) != len(ranked)
                    or not eligible(ranked, query, engine.release).all()):
                raise ValueError(f"Functional check failed for {category}.")
            if category == "new_user_no_history":
                expected = engine.factors.popularity(query, min(20, spec["k"]))
                if not np.array_equal(ranked, expected):
                    raise ValueError("A user without interaction history must receive popularity fallback.")
            records.append(dict(query_movie=query.anchors[0] if query.anchors else None,
                                recommendations=ranked.tolist(),
                                tmdb_recommendations=int(engine.baseline.in_tmdb[ranked].sum()),
                                movielens_recommendations=int(engine.baseline.in_movielens[ranked].sum()),
                                without_base_cf=int((engine.factors.movie_rows[ranked] < 0).sum())))
        result[category] = {"queries": len(queries), "examples": records}
    return result


def run_optimization(work, config, audit_text):
    with run_stage(work, "05_optimization", config) as (path, state):
        start = time.perf_counter()
        stages = upstream_inputs(config, work)
        stage_manifest = {name: sha256(root / "manifest.json") for name, (root, _) in stages.items()}
        prep, origin = stages["01_preprocessing"]
        state.update(identity=origin["identity"], datasets=origin["datasets"], upstream_manifest_sha256=stage_manifest)
        catalogue = pd.read_parquet(prep / "catalogue.parquet")
        windows = read_json(prep / "preprocessing_report.json")["windows"]
        check_inputs(stages, catalogue, windows)
        release = available(catalogue)
        content = Content.load(stages["02_content"][0], catalogue, release, config["threads"])
        factors = Factors(stages["03_mf"][0], release)
        old, old_info = stages["04_hybrid"]
        frozen = old_info["config"]
        original = read_json(old / "hybrid_metrics.json")
        if original != old_info["metrics"]:
            raise ValueError("Notebook 04's metric file and manifest disagree.")
        write_json(path / "notebook04_frozen_metrics.json", original)
        if any(read_json(old / "ranking_config.json").get(k) != frozen[k] for k in
               ("candidates_per_source", "selection_k", "weighted_weights")):
            raise ValueError("Notebook 04's ranking configuration and manifest disagree.")
        engine = Retrieval(Hybrid(catalogue, content, factors, frozen), prep, windows["base_train"]["last"], config)
        cohort = Cohorts(engine)
        phases = {"load_and_verify_s": round(time.perf_counter() - start, 2)}
        selected, sweep, overlaps, searches, models, schemas, excluded = {}, {}, {}, {}, {}, {}, {}
        benchmarks, intervals, resource, raw, ablations = {}, {}, {}, [], {}
        with threadpool_limits(limits=config["threads"]):
            for mode in MODES:
                start = time.perf_counter()
                val, val_history, val_missing = load_queries(engine, prep, "validation", mode, frozen, config)
                cached = list_cache(engine, val, mode, max(config["candidate_sizes"]), val_history)
                sweep[mode], overlaps[mode] = sweep_retrieval(engine, mode, val, cached, val_history, cohort, config)
                selected[mode] = choose_retrieval(sweep[mode], config)
                ablations[mode] = leave_one_source_out(engine, val, cached, selected[mode], cohort)
                phases[f"{mode}_retrieval_validation_s"] = round(time.perf_counter() - start, 2)
                print(f"{mode}: selected {selected[mode]['method']} at K={selected[mode]['k']}", flush=True)
                start = time.perf_counter()
                validation = groups(engine, val, cached, selected[mode], val_history)
                del cached
                train, train_history, train_missing = load_queries(engine, prep, "rank_train", mode, frozen, config)
                cached = list_cache(engine, train, mode, selected[mode]["k"], train_history)
                training = groups(engine, train, cached, selected[mode], train_history)
                (schemas[mode], models[mode]), searches[mode] = search_ranker(engine, training, validation, val, config)
                models[mode].save_model(str(path / f"{mode}_optimized_lightgbm.txt"))
                phases[f"{mode}_ranking_training_and_selection_s"] = round(time.perf_counter() - start, 2)
                schemas[mode]["feature_names"] = models[mode].feature_name()
                excluded[mode] = {"rank_train": train_missing, "validation": val_missing}
                del cached, training, validation, train, val
                write_json(path / "retrieval_validation.json", sweep)
                write_json(path / "hyperparameter_search.json", searches)
            # Write both selections before any test labels are parsed.
            write_json(path / "selected_configurations.json", selected)
            write_json(path / "ranker_schemas.json", schemas)
            write_json(path / "source_ablation.json", {"overlap_by_budget": overlaps, "leave_one_source_out": ablations})
            for mode in MODES:
                start = time.perf_counter()
                test, history, excluded[mode]["test"] = load_queries(engine, prep, "test", mode, frozen, config)
                old_model = lgb.Booster(model_file=str(old / f"{mode}_lightgbm.txt"))
                if old_model.feature_name() != list(FEATURES):
                    raise ValueError(f"Unexpected Notebook 04 {mode} model schema.")
                with memory_sample() as resource[mode]:
                    records = benchmark(engine, test, history, old_model, models[mode], mode, selected[mode], cohort)
                phases[f"{mode}_heldout_s"] = round(time.perf_counter() - start, 2)
                benchmarks[mode] = {scope: {name: summarize(rows, cohort) for name, rows in results.items()}
                                    for scope, results in records.items()}
                intervals[mode] = {}
                for scope, results in records.items():
                    intervals[mode][scope] = {metric: paired_bootstrap(
                        results["optimized_lightgbm"], results["notebook4_lightgbm"], config["seed"],
                        config["bootstrap_draws"], key=metric) for metric in ("ndcg10", "recall10", "candidate_recall")}
                    for name, rows in results.items():
                        raw.extend({**row, "mode": mode, "scope": scope, "model": name,
                                    "slices": ",".join(row["slices"])} for row in rows)
            functional = functional_checks(engine, selected, models)
        pd.DataFrame(raw).to_parquet(path / "heldout_per_query.parquet", index=False, compression="zstd")
        frozen_metrics = {mode: {"ndcg10": original[mode]["test"]["approaches"]["lightgbm"]["top_k"]["10"]["ndcg"],
                                 "candidate_recall": original[mode]["test"]["candidate_recall"],
                                 "queries": original[mode]["test"]["approaches"]["lightgbm"]["queries"]} for mode in MODES}
        comparisons = {"frozen": frozen_metrics, "test": benchmarks, "paired_bootstrap": intervals,
                       "ineligible_labels_preserved": excluded}
        write_json(path / "heldout_benchmarks.json", comparisons)
        write_json(path / "cold_start.json", {"functional": functional,
                   "test_slices": {mode: benchmarks[mode]["native"]["optimized_lightgbm"]["slices"] for mode in MODES}})
        sizes = {file.name: file.stat().st_size for file in sorted(path.glob("*lightgbm.txt"))}
        performance = {"cpu_threads": config["threads"], "gpu_mf_retrieval": engine.gpu is not None,
                       "peak_rss_by_test_mode": resource, "optimized_model_bytes": sizes,
                       "phase_seconds": phases,
                       "frozen_model_bytes": {mode: (old / f"{mode}_lightgbm.txt").stat().st_size for mode in MODES},
                       "latency": {mode: {scope: {name: {k: entry[k] for k in ("retrieval", "ranking", "end_to_end")}
                                                 for name, entry in results.items()} for scope, results in
                                           benchmarks[mode].items()} for mode in MODES}}
        write_json(path / "latency_and_memory.json", performance)
        write_json(path / "execution_config.json", {"optimization": config, "frozen_query_and_baseline": frozen,
                                                   "upstream_manifest_sha256": stage_manifest})
        save_plots(path, sweep, benchmarks, overlaps, models, selected)
        write_report(path, audit_text, config, selected, comparisons, overlaps)
        state["metrics"] = {mode: {"selected": selected[mode], "frozen": frozen_metrics[mode],
                                   "test": benchmarks[mode]["native"]["optimized_lightgbm"]["quality"],
                                   "candidate_recall": benchmarks[mode]["native"]["optimized_lightgbm"]["candidate_recall"],
                                   "paired_ndcg10": intervals[mode]["native"]["ndcg10"]} for mode in MODES}
        total = sum(file.stat().st_size for file in path.iterdir() if file.is_file())
        if total >= config["zip_limit_mib"] * 2**20 or shutil.disk_usage(path).free <= total + 128 * 2**20:
            raise RuntimeError("The ZIP requires more available disk space or a higher zip_limit_mib.")
    return state["metrics"]


def write_report(path, audit, config, selected, comparisons, overlaps):
    lines = ["# Notebook 05 optimization report", "",
             f"Experiment smoke mode is {config['smoke']}. The comparison uses frozen labels and query limits from Notebook 04.",
             "The test set is opened after both mode configurations and rankers have been selected on validation data.", "",
             "| Mode | Validation retrieval | Test queries | Frozen NDCG@10 | 04 replay NDCG@10 | 05 NDCG@10 | 04 candidate recall | 05 matched-budget recall | 05 selected-budget recall |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for mode in MODES:
        rows, spec = comparisons["test"][mode]["native"], selected[mode]
        frozen = comparisons["frozen"][mode]
        baseline, new, matched = (rows[key] for key in ("notebook4_lightgbm", "optimized_lightgbm", "optimized_matched"))
        lines.append(f"| {mode} | {spec['method']} @ {spec['k']} | {new['queries']} | {frozen['ndcg10']:.4f} | "
                     f"{baseline['quality']['ndcg10']:.4f} | {new['quality']['ndcg10']:.4f} | "
                     f"{baseline['candidate_recall']:.2%} | {matched['candidate_recall']:.2%} | {new['candidate_recall']:.2%} |")
    lines.extend(["", "## Targets and paired uncertainty", ""])
    for mode in MODES:
        row = comparisons["test"][mode]["native"]["optimized_lightgbm"]
        goal_recall, goal_ndcg = (0.20, 0.085) if mode == "movie" else (0.35, 0.250)
        ndcg = row["quality"]["ndcg10"]
        recall = row["candidate_recall"]
        ci = comparisons["paired_bootstrap"][mode]["native"]["ndcg10"]
        lines.append(f"- {mode.capitalize()} reached {recall:.2%} candidate recall (target {goal_recall:.0%}) and "
                     f"{ndcg:.4f} NDCG@10 (target {goal_ndcg:.3f}). The paired NDCG change was "
                     f"{ci['delta']:+.4f} with a query bootstrap 95% interval of [{ci['ci95'][0]:+.4f}, {ci['ci95'][1]:+.4f}].")
        if recall < goal_recall or ndcg < goal_ndcg:
            lines.append(f"  The retrieved pool's oracle NDCG@10 was {row['oracle_ndcg10']:.4f}. "
                         "Compare that ceiling and source contributions in the retrieval diagnostics to distinguish retrieval and scoring limits.")
        diagnostic = overlaps[mode][str(selected[mode]["k"])]
        sources = sorted(diagnostic["unique_relevant"].items(), key=lambda item: -item[1])
        contributions = ", ".join(f"{name} ({count:,})" for name, count in sources[:3])
        lines.append(f"  On validation, the largest unique relevant-title contributions were {contributions}. "
                     f"All independent sources together missed {diagnostic['relevant_missing_from_all_sources']:,} relevant query–title pairs.")
        if not selected[mode]["met_latency_budget"]:
            lines.append(f"  No hybrid met the measured validation P95 budget of {config['retrieval_p95_budget_ms']:.0f} ms. "
                         "Selection used the fastest hybrid within the candidate cap.")
    lines.extend(["", "Direct size-sweep timings use a fixed validation sample. Held-out latency sums timed source work, "
                  "fusion, feature construction and scoring for each path. Source lists are fetched once at the larger "
                  "of the selected and matched budgets. This can overstate latency for smaller paths. Sampled process "
                  "RSS includes shared indexes and may miss short spikes. The manifest records the process high-water mark.", "",
                  "The ranker comparison uses the selected identical candidate pool. Matched-budget candidate retrieval uses "
                  "the Notebook 04 union length for each query. Source overlap is reported by budget using mean pairwise Jaccard. "
                  "Candidate recall and ranking quality are macro-averaged. Binary MAP@10 divides by the lesser of 10 and "
                  "the number of relevant titles. Functional cold-start cases use catalogue IDs and provide coverage examples.", "",
                  "The paired intervals resample queries with replacement. Movie queries can share underlying users and "
                  "therefore the intervals are descriptive. Smoke metrics use a subset of queries. A full replay may differ "
                  "slightly with library versions, ANN ordering or hardware. Frozen metrics remain in their original artifact.", "", audit])
    (path / "optimization_report.md").write_text("\n".join(lines), encoding="utf-8")
