"""Small validation sweep. Test data never participate in routing decisions."""
from pathlib import Path
from time import perf_counter
import hashlib
import json
import tempfile
import zipfile

import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits
from tqdm.auto import tqdm

from src.artifacts import SCHEMA, SPLITS, read_json, sha256, versions, write_json
from src.evaluation.ann06 import percentiles
from src.evaluation.benchmark06 import stratified
from src.evaluation.optimization_metrics import quality, paired_bootstrap
from src.evaluation.protocol import eligible, historical_queries, Query, top_ids
from src.inference.artifacts import FINAL, STAGES, bundle_files, inputs, source_digest, validated_stage
from src.inference.engine import RecommendationEngine, SCHEMAS

MOVIE = ("rollback", "conditional", "reserve_5", "reserve_10", "reserve_20")


def configuration(paths, manifests, cfg, signature):
    _, two, _, four, five, six, seven = STAGES
    selection = read_json(paths[seven] / "frozen_selection.json")["movie"]
    fixture = manifests[seven]["config"]["smoke"]
    retrieval = read_json(paths[six] / "retrieval_configurations.json")
    if retrieval != read_json(paths[seven] / "retrieval_and_mappings.json")["retrieval"]:
        raise ValueError("Notebook 07 used different retrieval settings")
    if not fixture:
        if (selection["selection"]["selected"] != "06/stage2_500" or
                retrieval["modes"]["movie"]["k"] != 1000 or "coef" not in selection["first"] or
                sha256(paths[seven] / "movie_selected_ranker.txt") != sha256(paths[seven] / "movie_stage2_500.txt")):
            raise ValueError("Expected the verified 07 two-stage movie model")
    size = next(int(name.split("_")[-1]) for name in selection["finalists"]
                if name.startswith("06/stage2_")) if fixture else 500
    return dict(version="cinematch-08-" + signature[:16], smoke=cfg["smoke"], fixture=fixture,
                threads=cfg["threads"], max_limit=cfg["max_limit"], first=selection["first"],
                shortlist=size, ranker=f"movie_stage2_{size}.txt", encoder=manifests[two]["config"],
                hybrid=manifests[four]["config"], legacy=manifests[five]["config"],
                retriever=manifests[six]["config"], ann=retrieval["semantic"],
                retrieval=retrieval["modes"]["movie"], policy="rollback", sparse_limit=0)


def queries(engine, prep, cfg, mode, split):
    # Notebook 07 uses base_train, base_dev and rank_train history for both snapshots.
    qs = historical_queries(prep, SPLITS[:3], split, mode, engine.base.catalogue, engine.base.config)
    if split == "validation" or cfg["smoke"]:
        n = cfg["validation_queries"] if split == "validation" else cfg["smoke_queries"]
        qs = stratified(qs, n, cfg["seed"])
    return qs


def run_route(engine, mode, name, q):
    if mode == "movie":
        return engine.movie(q, name)
    return engine.personal(q, 0 if name == "nb4" else int(name.split("_")[1]), replay=name == "nb4")


def score_mean(scores, mask):
    if scores is not None and mask.any():
        valid = scores[mask]
        if np.isfinite(valid).any():
            return float(valid[np.isfinite(valid)].mean())
    return None


def row_for(engine, q, result, ms):
    ids, short, ranked = result.pool, result.shortlist, result.ids
    if (not eligible(ids, q, engine.engine.release).all() or not np.isin(short, ids).all() or
            not np.isin(ranked, short).all() or any(len(np.unique(x)) != len(x) for x in (ids, short, ranked))
            or not np.isfinite(result.scores).all()):
        raise ValueError("Eligibility, uniqueness or scoring failed")
    if q.user is None and len(ids) > engine.config["retrieval"]["k"]:
        raise ValueError("Movie candidate budget exceeded")
    targets = np.fromiter(q.relevant, np.int32)
    cold = engine.cold
    relevant_cold = targets[cold[targets]]
    warm = targets[~cold[targets]]
    def ndcg(items):
        return quality(ranked, set(items))["ndcg10"] if len(items) else None
    hits = np.isin(targets, ids)
    history = "none" if not q.history_size else ("sparse" if q.history_size < 3 else
                                                "medium" if q.history_size < 20 else "active")
    metrics = quality(ranked, q.relevant)
    return dict(query_key=int(q.key), history=history, history_size=q.history_size,
                factor=q.user in engine.factors.user_rows, strategy=result.strategy, latency_ms=ms,
                recommended=ranked.tolist(), scores=result.scores.tolist(),
                **{k: v for k, v in metrics.items() if k.endswith("10")},
                candidate_size=len(ids), candidate_recall=float(hits.mean()), shortlist_size=len(short),
                cold_available=int(cold[ids].sum()), cold_retained=int(cold[short].sum()),
                cold_exposure=int(cold[ranked].sum()), cold_targets=len(relevant_cold),
                cold_retrieved=int(np.isin(relevant_cold, ids).sum()),
                cold_shortlist=int(np.isin(relevant_cold, short).sum()),
                cold_hits=int(np.isin(relevant_cold, ranked).sum()), cold_ndcg10=ndcg(relevant_cold),
                warm_ndcg10=ndcg(warm), semantic_count=result.semantic_count,
                stage_cold=score_mean(result.stage_scores, cold[ids]),
                stage_warm=score_mean(result.stage_scores, ~cold[ids]),
                score_cold=score_mean(result.final_scores, cold[short]),
                score_warm=score_mean(result.final_scores, ~cold[short]))


def ratio(a, b):
    return float(a / b) if b else None


def summary(rows, coverage, masks, mode):
    frame = pd.DataFrame(rows)
    stats = dict(queries=len(rows), latency=percentiles(frame.latency_ms))
    for key in ("ndcg10", "precision10", "recall10", "hit10", "candidate_recall", "candidate_size",
                "shortlist_size", "cold_ndcg10", "warm_ndcg10", "stage_cold", "stage_warm",
                "score_cold", "score_warm", "semantic_count"):
        valid = frame[key].dropna()
        stats[key] = float(valid.mean()) if len(valid) else None
    for key in ("cold_targets", "cold_retrieved", "cold_shortlist", "cold_hits", "cold_available",
                "cold_retained", "cold_exposure"):
        stats[key] = int(frame[key].sum())
    stats.update(cold_candidate_recall=ratio(stats["cold_retrieved"], stats["cold_targets"]),
                 cold_retention=ratio(stats["cold_retained"], stats["cold_available"]),
                 relevant_cold_retention=ratio(stats["cold_shortlist"], stats["cold_retrieved"]),
                 labeled_cold_queries=int(frame.cold_ndcg10.count()),
                 coverage={stage: {key: ratio((seen & mask).sum(), mask.sum()) for key, mask in masks.items()}
                           for stage, seen in coverage.items()})
    if mode == "personal":
        stats["segments"] = {f"{key}_{value}": dict(queries=len(part), ndcg10=float(part.ndcg10.mean()),
                             hit10=float(part.hit10.mean()), candidate_recall=float(part.candidate_recall.mean()),
                             latency=percentiles(part.latency_ms))
                             for key in ("factor", "history") for value, part in frame.groupby(key)}
    return stats


def evaluate(engine, mode, split, qs, names, cfg, output):
    masks = dict(catalogue=np.ones(len(engine.cold), bool), cold=engine.cold,
                 tmdb_only=engine.base.in_tmdb & ~engine.base.in_movielens,
                 indian=engine.base.catalogue.is_indian.to_numpy())
    seen = {name: {key: np.zeros(len(engine.cold), bool) for key in ("pool", "shortlist", "top10")}
            for name in names}
    data = {name: [] for name in names}
    for i, q in enumerate(tqdm(qs, desc=f"{mode} {split}")):
        # Rotate order. Every timed call includes retrieval, ranking and response construction.
        idx = i % len(names)
        for name in names[idx:] + names[:idx]:
            start = perf_counter()
            result = run_route(engine, mode, name, q)
            engine._response(result)
            ms = (perf_counter() - start) * 1000
            for key, items in zip(seen[name], (result.pool, result.shortlist, result.ids), strict=True):
                seen[name][key][items] = True
            data[name].append(row_for(engine, q, result, ms))
    results = {}
    for name, rows in data.items():
        item = summary(rows, seen[name], masks, mode)
        item["paired_vs_control"] = paired_bootstrap(rows, data[names[0]], cfg["seed"], cfg["bootstrap_draws"])
        results[name] = item
        print(split, name, "NDCG@10", round(item["ndcg10"], 6), "P95 ms", round(item["latency"]["p95_ms"], 2),
              "cold target pairs retrieved", item["cold_retrieved"], flush=True)
    table = pd.concat([pd.DataFrame(rows).assign(policy=name) for name, rows in data.items()], ignore_index=True)
    table.to_parquet(output / f"{mode}_{split}.parquet", index=False, compression="zstd")
    return results


def functional(engine, policy, cfg):
    base = engine.base
    flags = dict(tmdb_only=base.in_tmdb & ~base.in_movielens, ml_only=base.in_movielens & ~base.in_tmdb,
                 indian=base.catalogue.is_indian.to_numpy(), incomplete=~base.has_overview, cold=engine.cold)
    report = {}
    for label, mask in flags.items():
        ids = np.flatnonzero(mask)
        examples = []
        for i in np.linspace(0, len(ids) - 1, min(len(ids), cfg["functional_queries"]), dtype=int):
            anchor = int(ids[i])
            r = engine.movie(Query(anchor, (anchor,)), policy)
            opposite = base.in_movielens if label == "tmdb_only" else base.in_tmdb
            examples.append(dict(anchor=anchor, ids=r.ids.tolist(), strategy=r.strategy,
                                 valid=bool(len(r.ids) and anchor not in r.ids and len(set(r.ids)) == len(r.ids)),
                                 cross_retrieved=bool(opposite[r.pool].any()), cross_top10=bool(opposite[r.ids].any())))
        report[label] = examples
    report["valid"] = (all(x["valid"] for group in report.values() for x in group)
                       and all(not report[k] or any(x["cross_retrieved"] for x in report[k])
                               for k in ("tmdb_only", "ml_only")))
    return report


def publish08(folder, work, state):
    from src.evaluation.run07 import verify_archive
    archive = work / (FINAL + ".zip")
    if archive.exists():
        raise FileExistsError(archive)
    entries = [dict(filename=f.name, bytes=f.stat().st_size, sha256=sha256(f))
               for f in sorted(folder.iterdir()) if f.is_file()]
    completed = dict(state, artifacts=entries, archive=archive.name, status="complete")
    payload = json.dumps(completed, allow_nan=False, indent=2).encode()
    temporary = folder / "verified.tmp"
    with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        for row in entries:
            bundle.write(folder / row["filename"], row["filename"])
        bundle.writestr("manifest.json", payload)
    verify_archive(temporary, json.loads(payload))
    (folder / "manifest.json").write_bytes(payload)
    temporary.rename(archive)


def run08(work, cfg, sources):
    from src.evaluation.run07 import verify_archive
    start = perf_counter()
    output = work / FINAL
    fingerprints = {k: source_digest(v) for k, v in sources.items()}
    with inputs(cfg, work) as (paths, manifests, hashes), threadpool_limits(limits=cfg["threads"]):
        signature = hashlib.sha256(json.dumps([hashes, cfg, fingerprints, versions()], sort_keys=True).encode()).hexdigest()
        if output.exists() or (work / (FINAL + ".zip")).exists():
            old = validated_stage(output, FINAL)
            if old["signature"] != signature:
                raise ValueError("Use a fresh work_root for a new validation run")
            verify_archive(work / (FINAL + ".zip"), old)
            return old["metrics"]
        prior = (paths[STAGES[-1]] / "ranking_implementation.py.txt").read_text(encoding="utf-8")
        for name in ("src.ranking.features07", "src.ranking.training07", "src.ranking.hybrid",
                     "src.ranking.retrieval06", "src.ranking.optimized_retrieval"):
            if not prior.partition("# " + name + "\n")[2].lstrip().startswith(sources[name].strip()):
                raise ValueError(f"Frozen ranking implementation changed: {name}")
        model = configuration(paths, manifests, cfg, signature)
        files = bundle_files(paths, manifests, model)
        engine = RecommendationEngine(paths, model)
        print("Initialized", engine.health(), flush=True)
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            folder = Path(tmp)
            write_json(folder / "feature_schema.json", SCHEMAS)
            write_json(folder / "assembly.json", dict(files=files, total_bytes=sum(x["bytes"] for x in files),
                       module="src.inference.artifacts", input_manifests=hashes))
            write_json(folder / "movie_first_stage.json", model["first"])
            prep = paths[STAGES[0]]
            modes = ("movie", "personal")
            val = {}
            for mode in modes:
                qs = queries(engine, prep, cfg, mode, "validation")
                if mode == "movie":
                    names = list(MOVIE)
                    probe = index_probe(engine, qs)
                else:
                    names = ["nb4"] + [f"sparse_{x}" for x in cfg["sparse_limits"]]
                val[mode] = evaluate(engine, mode, "validation", qs, names, cfg, folder)
            checks = {name: functional(engine, name, cfg) for name in MOVIE}
            checks["onboarding"] = dict(popularity=engine.get_popular_movies(),
                preferences=engine.recommend_for_new_user(genres=["Action"], languages=["English", "Telugu"]),
                favorites=engine.recommend_for_new_user(favorites=[0]))
            write_json(folder / "functional.json", checks)
            write_json(folder / "index_probe.json", probe)
            write_json(folder / "validation.json", val)
            selection = choose(val, checks, cfg)
            model.update(policy=selection["movie"], sparse_limit=int(selection["personal"].split("_")[-1])
                         if selection["personal"] != "nb4" else 0, replay_personal=selection["personal"] == "nb4")
            write_json(folder / "model_config.json", model)
            frozen = sha256(folder / "model_config.json")
            print("Frozen before held-out evaluation", selection, frozen, flush=True)
            test, metrics = {}, {}
            for mode, control in zip(modes, ("rollback", "nb4"), strict=True):
                names = list(dict.fromkeys((control, selection[mode])))
                qs = queries(engine, prep, cfg, mode, "test")
                test[mode] = evaluate(engine, mode, "test", qs, names, cfg, folder)
                metrics[mode] = test[mode][selection[mode]]
            if sha256(folder / "model_config.json") != frozen:
                raise ValueError("Selection changed during evaluation")
            reg = regression(paths, model, cfg, folder)
            write_json(folder / "regression.json", reg)
            write_json(folder / "heldout.json", test)
            write_json(folder / "evaluation_summary.json", dict(selection=selection, metrics=metrics, regression=reg,
                       validation={mode: val[mode][selection[mode]] for mode in modes}))
            write_json(folder / "latency.json", {split: {mode: {key: v["latency"] for key, v in report.items()}
                       for mode, report in data.items()} for split, data in (("validation", val), ("test", test))})
            lines = ["# CineMatch final validation", "", "Smoke fixture or limited run" if cfg["smoke"] else "Full run",
                     "", "Frozen policies use validation only. Timings cover resident local scoring and response construction.",
                     "Functional checks measure availability. Only historical labels contribute to ranking metrics.", "",
                     f"Filtered FAISS filled {probe['mean_fill']:.1%} of the largest requested reserve on validation probes. "
                     f"A second flat index would store {probe['extra_flat_vector_bytes'] / 2**20:.1f} MiB of vectors. "
                     "The run reuses the full index. A dedicated index was not timed.", ""]
            for mode, item in metrics.items():
                ci = item["paired_vs_control"]["ci95"]
                lines.extend([f"## {mode} / {selection[mode]}", "",
                    f"NDCG@10 {item['ndcg10']:.6f}, paired change interval [{ci[0]:+.6f}, {ci[1]:+.6f}]. "
                    f"Candidate recall {item['candidate_recall']:.2%}, P95 {item['latency']['p95_ms']:.2f} ms.",
                    f"Of {item['cold_targets']} labeled cold pairs, {item['cold_retrieved']} entered retrieval, "
                    f"{item['cold_shortlist']} survived shortlisting and {item['cold_hits']} reached the top ten.", ""])
                if not item["cold_hits"]:
                    lines.append("There is no evidence of successful cold-target ranking in this run.")
                if item["latency"]["p95_ms"] > cfg["max_p95_ms"] or ci[1] < 0:
                    lines.append("Hold deployment and review the frozen control.")
            (folder / "engineering_report.md").write_text("\n".join(lines), encoding="utf-8")
            state = dict(schema=SCHEMA, stage=FINAL, version=model["version"], config=cfg, smoke=cfg["smoke"],
                         identity=manifests[STAGES[0]]["identity"], upstream_manifest_sha256=hashes,
                         source_versions={name: info["schema"] for name, info in manifests.items()},
                         runtime_sources={k: v for k, v in fingerprints.items() if k.startswith(("src.ranking.",
                         "src.models.", "src.inference.")) or k in ("src.artifacts", "src.evaluation.protocol",
                         "src.evaluation.ann06", "src.evaluation.optimization_metrics", "src.data.preprocess", "src.data.sources")},
                         sources=fingerprints, signature=signature, library_versions=versions(), selection=selection,
                         model_config_sha256=frozen, feature_schema=SCHEMAS, metrics=metrics,
                         elapsed_seconds=perf_counter() - start)
            publish08(folder, work, state)
            Path(folder).rename(output)
        print("Verified", work / (FINAL + ".zip"), flush=True)
        return metrics


def choose(val, checks, cfg):
    movie, personal = val["movie"], val["personal"]
    def affordable(r):
        return r["latency"]["p95_ms"] <= cfg["max_p95_ms"]
    def acceptable(name):
        r, ref = movie[name], movie["rollback"]
        return (affordable(r) and checks[name]["valid"] and
                all(ref[k] is None or (r[k] is not None and r[k] >= ref[k] - cfg["movie_tolerance"])
                    for k in ("ndcg10", "warm_ndcg10")))
    candidates = [n for n in MOVIE[2:] if acceptable(n) and
                  movie[n]["cold_retrieved"] > movie["rollback"]["cold_retrieved"]]
    preferred = [n for n in candidates if movie[n]["latency"]["p95_ms"] <= cfg["movie_target_ms"]]
    if candidates:
        policy = max(preferred or candidates, key=lambda n: (movie[n]["ndcg10"], movie[n]["cold_retrieved"]))
    else:
        policy = "conditional" if acceptable("conditional") else "rollback"
    options = [n for n, r in personal.items() if n != "nb4" and affordable(r)
               and r["ndcg10"] >= personal["nb4"]["ndcg10"] - 1e-12]
    preferred = [n for n in options if personal[n]["latency"]["p95_ms"] <= cfg["personal_target_ms"]]
    route = max(preferred or options, key=lambda n: personal[n]["ndcg10"], default="nb4")
    return {"movie": policy, "personal": route}


def index_probe(engine, qs):
    k = round(engine.config["retrieval"]["k"] * .2)
    counts, times, probe_ids = [], [], []
    for q in qs[:40]:
        start = perf_counter()
        ids, _ = engine._semantic(q, k, cold_only=True)
        times.append((perf_counter() - start) * 1000)
        counts.append(len(ids))
        probe_ids.append(ids)
    # Exact cold-only reference, streamed once without materializing another full FAISS index.
    sample = qs[:5]
    profiles = np.stack([engine.content.semantic_profile(q) for q in sample])
    exact = [np.empty(0, np.int32) for _ in sample]
    scores = [np.empty(0, np.float32) for _ in sample]
    rows = np.flatnonzero(engine.cold).astype(np.int32)
    for start in range(0, len(rows), 8192):
        ids = rows[start:start + 8192]
        dots = engine.engine.embeddings[ids] @ profiles.T
        for i, q in enumerate(sample):
            valid = eligible(ids, q, engine.engine.release)
            pool = np.r_[exact[i], ids[valid]]
            values = np.r_[scores[i], dots[valid, i]]
            idx = top_ids(np.arange(len(pool)), values, k)
            exact[i], scores[i] = pool[idx], values[idx]
    reference = [dict(available_at_k=len(ref), retrieved=len(got),
                      overlap=ratio(len(set(ref) & set(got)), len(ref))) for ref, got in zip(exact, probe_ids)]
    return dict(queries=len(counts), requested=k, mean_fill=ratio(sum(counts), k * len(counts)),
                exact_cold_reference=reference,
                cold_fraction=float(engine.cold.mean()), search_ms=percentiles(times),
                extra_flat_vector_bytes=int(engine.cold.sum() * engine.engine.embeddings.shape[1] * 4),
                dedicated_index=False, underfilled_queries=sum(n < k for n in counts))


def regression(paths, model, cfg, output):
    seven = paths[STAGES[-1]]
    report = {}
    for mode, control, previous in (("movie", "rollback", "06/stage2_" + str(model["shortlist"])),
                                    ("personal", "nb4", "04/04")):
        archive = pd.read_parquet(seven / f"{mode}_test_queries.parquet")
        frozen = archive[archive.method == previous].set_index("query_key")
        raw = pd.read_parquet(output / f"{mode}_test.parquet")
        replay = raw[raw.policy == control].set_index("query_key")
        shared = replay.index.intersection(frozen.index)
        if len(shared) != len(replay) or (not cfg["smoke"] and len(shared) != len(frozen)):
            raise ValueError(f"Historical query mismatch for {mode}")
        a, b = replay.loc[shared], frozen.loc[shared]
        same = sum(np.array_equal(x, y[:10]) for x, y in zip(a.recommended, b.recommended_ids, strict=True))
        report[mode] = dict(queries=len(shared), identical_top10=same,
                            max_ndcg_error=float((a.ndcg10 - b.ndcg10).abs().max()),
                            max_recall_error=float((a.candidate_recall - b.candidate_recall).abs().max()))
        if same != len(shared) or max(report[mode]["max_ndcg_error"], report[mode]["max_recall_error"]) > 1e-10:
            raise ValueError(f"Frozen {mode} regression failed: {report[mode]}")
    return report
