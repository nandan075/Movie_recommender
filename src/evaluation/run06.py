"""Orchestrate Notebook 06 with frozen controls and verified publication."""
from pathlib import Path
import hashlib
import json
import os
import platform
import shutil
import sys
from tempfile import TemporaryDirectory
import time
import zipfile

import faiss
import lightgbm as lgb
import numpy as np
import pandas as pd
import psutil
from threadpoolctl import threadpool_limits

from src.artifacts import SCHEMA, SPLITS, find_stage, read_json, require_same_run, sha256, versions, write_json
from src.evaluation.ann06 import ann_sweep, percentiles, restore_ann
from src.evaluation.benchmark06 import (PAIRS, Pipelines, evaluate, latency_requests, paired_report, screen,
                                         stratified, summarize)
from src.evaluation.optimization_metrics import Cohorts, memory_sample, paired_bootstrap, retrieval_summary
from src.evaluation.optimization_run import REQUIRED, check_inputs
from src.evaluation.protocol import Query, available, historical_queries
from src.models.content import Content
from src.models.factorization import Factors
from src.ranking.hybrid import FEATURES, Hybrid, fit_rankers
from src.ranking.optimized_ranker import candidate_features, groups as legacy_groups, search_ranker as legacy_ranker
from src.ranking.optimized_retrieval import Retrieval, list_cache, profile_histories
from src.ranking.ranker06 import FEATURES06, FeatureBuilder, fit06, groups
from src.ranking.retrieval06 import FastRetriever, snapshots
from src.evaluation.visuals06 import figures, engineering_report


MODES = ("movie", "personal")
STAGE = "06_optimization"
REQUIRED06 = {**REQUIRED, "05_optimization": ("movie_optimized_lightgbm.txt", "personal_optimized_lightgbm.txt",
             "selected_configurations.json", "ranker_schemas.json", "execution_config.json",
             "heldout_benchmarks.json", "notebook04_frozen_metrics.json")}


def inputs(config, work):
    stages = {}
    for name, required in REQUIRED06.items():
        override = config["input_overrides"].get(name)
        roots = [Path(override)] if override else [Path(config["input_root"]), work / name]
        stages[name] = find_stage(name, required, roots, verify=True)
        print(f"06 verified {name}: {stages[name][0]}", flush=True)
    require_same_run(*(info for _, info in stages.values()))
    hashes = {name: sha256(root / "manifest.json") for name, (root, _) in stages.items()}
    fifth = stages["05_optimization"][1]
    if any(fifth.get("upstream_manifest_sha256", {}).get(name) != hashes[name] for name in REQUIRED):
        raise ValueError("Notebook 05 must reference the exact attached 01–04 manifests.")
    if not config["smoke"] and (fifth["config"]["smoke"] or fifth["identity"]["smoke"]):
        raise ValueError("Full Notebook 06 requires full upstream outputs, including Notebook 05.")
    previous = stages["04_hybrid"][0]
    fifth_root = stages["05_optimization"][0]
    if read_json(fifth_root / "notebook04_frozen_metrics.json") != read_json(previous / "hybrid_metrics.json"):
        raise ValueError("Notebook 05 and attached Notebook 04 disagree on the frozen reference.")
    return stages, hashes


def fingerprint(config, hashes, code):
    settings = {key: value for key, value in config.items()
                if key not in {"resume", "input_root", "input_overrides", "work_root"}}
    hardware = (platform.platform(), platform.machine(), platform.processor(), os.cpu_count(), faiss.get_compile_options())
    value = json.dumps([settings, hashes, code, versions(), hardware], sort_keys=True)
    return hashlib.sha256(value.encode()).hexdigest()


def contexts(engine, prep, mode, window, frozen, config, limit=None, legacy05=None):
    previous = SPLITS[:2] if window == "rank_train" else SPLITS[:3]
    queries = historical_queries(prep, previous, window, mode, engine.catalogue, frozen)
    if config["smoke"]:
        limit = min(limit or config["smoke_queries"], config["smoke_queries"])
    if limit:
        queries = stratified(queries, limit, config["seed"])
    start = time.perf_counter()
    history = snapshots(prep, previous, queries, frozen["positive_rating"], engine.release,
                        config["profile_history"]) if mode == "personal" else {}
    old = (profile_histories(prep, previous, queries, frozen, engine.release, legacy05["profile_history"])
           if mode == "personal" and legacy05 else {})
    return queries, history, old, round(time.perf_counter() - start, 3)


def model_header_features(file):
    with file.open("rb") as stream:
        for line in stream:
            if line.startswith(b"feature_names="):
                return line.partition(b"=")[2].decode("utf-8").split()
            if line.startswith(b"Tree="):
                break
    return []


def load_models(engine, model_root, settings, mode, prep, frozen, old05, config, path, skipped):
    paths = {"04": model_root["04"] / f"{mode}_lightgbm.txt",
             "05": model_root["05"] / f"{mode}_optimized_lightgbm.txt"}
    models = {}
    schema = settings["schemas"][mode]["feature_names"]
    example = Query(0, (0,)) if mode == "movie" else Query(-1, user=-1)
    lists = engine.legacy.lists(example, mode, settings["specs"][mode]["k"])
    ids = engine.legacy.pool(example, lists, settings["specs"][mode]["method"], settings["specs"][mode]["k"])
    available_names = candidate_features(engine.legacy, example, ids, lists, None).columns.tolist()
    compatible = {"04": model_header_features(paths["04"]) == list(FEATURES),
                  "05": model_header_features(paths["05"]) == schema and all(name in available_names for name in schema)}
    for stage, valid in compatible.items():
        if valid:
            models[stage] = lgb.Booster(model_file=str(paths[stage]))
            continue
        print(f"06 {mode}: retraining a Notebook {stage} equivalent because its frozen feature schema cannot be reproduced",
              flush=True)
        train, _, train_old, _ = contexts(engine, prep, mode, "rank_train", frozen, config,
                                         config["rank_train_queries"], old05)
        if stage == "04":
            with TemporaryDirectory(prefix=".06_04_retrain_", dir=path.parent) as temporary:
                fitted, _ = fit_rankers(engine.base, train, Path(temporary), mode, {**frozen, "ablation": False})
                models[stage] = fitted["lightgbm"]
        else:
            val, _, val_old, _ = contexts(engine, prep, mode, "validation", frozen, config,
                                          config["rank_validation_queries"], old05)
            spec = settings["specs"][mode]
            training = legacy_groups(engine.legacy, train, list_cache(engine.legacy, train, mode, spec["k"], train_old),
                                     spec, train_old)
            validation = legacy_groups(engine.legacy, val, list_cache(engine.legacy, val, mode, spec["k"], val_old),
                                       spec, val_old)
            (_, models[stage]), _ = legacy_ranker(engine.legacy, training, validation, val,
                                                  {**old05, "threads": config["threads"]})
        substitute = path / f"{mode}_notebook{stage}_retrained_lightgbm.txt"
        models[stage].save_model(str(substitute))
        paths[stage] = substitute
        skipped.append({"experiment": f"{mode} frozen Notebook {stage} reranker", "status": "substituted",
                        "reason": "Frozen feature schema incompatible. Reported replay uses a separately retrained equivalent."})
    return (models["04"], models["05"]), paths, compatible


def model_selection(results, summaries, challenger, qualifying_retrieval, config):
    eligible = []
    reasons = {}
    for name, result in summaries.items():
        retrieval = result["latency"]["candidate_ms"]["p95_ms"]
        end = result["latency"]["total_ms"]["p95_ms"]
        trial = paired_bootstrap(results[name], results["04+04"], config["seed"], config["bootstrap_draws"])
        # The control remains the conservative choice unless validation supports a replacement.
        checks = {"retrieval_p95_ms": retrieval, "end_to_end_p95_ms": end,
                  "statistical_support": name == "04+04" or trial["ci95"][0] > 0,
                  "retrieval_screen_budget_met": name[:2] != "06" or qualifying_retrieval,
                  "validation_pair_vs04": trial}
        checks["qualified"] = (checks["statistical_support"] and checks["retrieval_screen_budget_met"] and
                               retrieval <= config["retrieval_budget_ms"] and end <= config["end_to_end_budget_ms"])
        if checks["qualified"]:
            eligible.append(name)
        reasons[name] = checks
    chosen = max(eligible, key=lambda name: (summaries[name]["ndcg10"], summaries[name]["candidate_recall"],
                                            -reasons[name]["end_to_end_p95_ms"])) if eligible else "04+04"
    return {"selected": chosen, "best_quality_validation": max(summaries, key=lambda name: summaries[name]["ndcg10"]),
            "screening_configuration": challenger, "any_qualified": bool(eligible), "validation": summaries,
            "checks": reasons, "production_replacement": "None. Review held-out and confidence reports before approval."}


def functional(pipeline, mode, spec, config, pair):
    catalogue, base = pipeline.engine.catalogue, pipeline.base
    masks = {"tmdb_only": base.in_tmdb & ~base.in_movielens, "movielens_only": base.in_movielens & ~base.in_tmdb,
             "shared": base.in_tmdb & base.in_movielens, "indian": catalogue.is_indian.to_numpy(),
             "cold_movie": base.factors.counts == 0, "missing_overview": ~pipeline.engine.has_overview}
    rows = {}
    for label, mask in masks.items():
        possible = np.flatnonzero(mask)
        positions = np.linspace(0, len(possible) - 1, min(config["functional_queries"], len(possible)), dtype=np.int32)
        samples = []
        for movie in possible[positions]:
            query = Query(int(movie), (int(movie),), -1 if mode == "personal" else None)
            ranked, _, _ = pipeline.request(pair, query, None, None, spec)
            opposite = (base.in_movielens if base.in_tmdb[movie] and not base.in_movielens[movie] else
                        base.in_tmdb if base.in_movielens[movie] and not base.in_tmdb[movie] else None)
            samples.append({"movie_id": int(movie), "recommendations": ranked.tolist(),
                            "contains_opposite_source": bool(opposite[ranked].any()) if opposite is not None else None})
        rows[label] = {"queries": len(samples), "examples": samples}
    if mode == "personal":
        cold = Query(-1, user=-1)
        ranked, _, _ = pipeline.request(pair, cold, None, None, spec)
        if not len(ranked) or not np.array_equal(ranked, base.factors.popularity(cold, len(ranked))):
            raise ValueError("A new user with no information must receive the global popularity order.")
        rows["new_user_no_history"] = {"queries": 1, "examples": [{"recommendations": ranked.tolist()}]}
    return rows


def save_table(path, name, rows):
    write_json(path / f"{name}.json", rows)
    pd.json_normalize(rows).to_csv(path / f"{name}.csv", index=False)


def source_ablation(engine, mode, spec, queries, history, history05, cohort, config):
    timings_queries = stratified(queries, config["screen_latency_queries"], config["seed"])
    result = {}
    variants = {"all": spec["sources"], **{f"without_{source}": [name for name in spec["sources"] if name != source]
                                         for source in spec["sources"]}}
    if "metadata" not in spec["sources"]:
        variants["with_metadata"] = [*spec["sources"], "metadata"]

    def compare(pool):
        rows = [pool(query) for query in queries]
        timings = []
        for query in timings_queries:
            start = time.perf_counter()
            pool(query)
            timings.append((time.perf_counter() - start) * 1000)
        return {**retrieval_summary(queries, rows, cohort), "timed_queries": len(timings),
                "latency": percentiles(timings)}

    for name, sources in variants.items():
        if sources:
            setting = {**spec, "sources": sources}
            result[name] = compare(lambda q: engine.pool(q, setting, history.get(q.user))[0])
    cap = spec["k"]
    result["metadata06_only"] = compare(lambda q: engine.lists(q, {"metadata": cap}, history.get(q.user))["metadata"])
    result["metadata05_only"] = compare(lambda q: engine.legacy.source(q, "metadata", cap, history05.get(q.user))[0])
    return result


def verify_publish(path, config, state, work):
    # Hash the files, verify the staged ZIP against those hashes, then publish completion.
    records = [{"filename": file.name, "bytes": file.stat().st_size, "sha256": sha256(file)}
               for file in sorted(path.iterdir()) if file.is_file() and file.name != "manifest.json"]
    manifest_path = path / "manifest.json"
    manifest = dict(state, schema=SCHEMA, stage=STAGE, status="complete", config=config, artifacts=records,
                    archive=f"{STAGE}.zip")
    staged_manifest = path / "manifest.complete.tmp"
    temporary_zip = work / f".{STAGE}.zip.tmp"
    output_zip = work / f"{STAGE}.zip"
    total = sum(item["bytes"] for item in records)
    if shutil.disk_usage(work).free <= total + 128 * 2**20:
        raise RuntimeError("Insufficient disk space to verify and publish the output ZIP.")
    write_json(staged_manifest, manifest)
    try:
        with zipfile.ZipFile(temporary_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as bundle:
            for item in records:
                bundle.write(path / item["filename"], item["filename"])
            bundle.write(staged_manifest, "manifest.json")
        with zipfile.ZipFile(temporary_zip) as bundle:
            if json.loads(bundle.read("manifest.json")) != manifest:
                raise ValueError("Archived manifest differs from the checked manifest.")
            for item in records:
                with bundle.open(item["filename"]) as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                if bundle.getinfo(item["filename"]).file_size != item["bytes"] or digest != item["sha256"]:
                    raise ValueError(f"ZIP verification failed for {item['filename']}")
        temporary_zip.replace(output_zip)
        staged_manifest.replace(manifest_path)
    finally:
        temporary_zip.unlink(missing_ok=True)
        staged_manifest.unlink(missing_ok=True)
    return manifest


def run06(work, config, code_signature, audit):
    start = time.perf_counter()
    work, path = Path(work), Path(work) / STAGE
    path.mkdir(parents=True, exist_ok=True)
    skipped, phases, raw, selection, ablations, raw_screen, batching = [], {}, [], {}, {}, [], {}
    signature = None
    owns_run = False
    try:
        stages, hashes = inputs(config, work)
        phases["verify_upstream_s"] = round(time.perf_counter() - start, 2)
        signature = fingerprint(config, hashes, code_signature)
        checkpoint = work / f".06_checkpoint_{signature[:16]}"
        checkpoint.mkdir(exist_ok=True)
        manifest_path = path / "manifest.json"
        if manifest_path.exists():
            previous_output = read_json(manifest_path)
            if previous_output.get("status") == "complete":
                if previous_output.get("experiment_signature") != signature or not config["resume"]:
                    raise FileExistsError("A completed Notebook 06 already uses this output folder. Use a new work_root.")
                find_stage(STAGE, [item["filename"] for item in previous_output["artifacts"]], [path], verify=True)
                archive_path = work / f"{STAGE}.zip"
                if not archive_path.is_file():
                    previous_output = verify_publish(path, config, {key: value for key, value in previous_output.items()
                                                     if key not in {"schema", "stage", "status", "config", "artifacts",
                                                                    "archive"}}, work)
                else:
                    with zipfile.ZipFile(archive_path) as bundle:
                        if json.loads(bundle.read("manifest.json")) != previous_output or bundle.testzip():
                            raise ValueError("Completed Notebook 06 archive failed resume verification.")
                return previous_output["metrics"]
            if previous_output.get("experiment_signature") not in {None, signature}:
                raise FileExistsError("Different experiments already used this output folder. Choose a new work_root.")
        write_json(manifest_path, dict(stage=STAGE, status="running", experiment_signature=signature))
        owns_run = True
        prep, origin = stages["01_preprocessing"]
        root04, manifest04 = stages["04_hybrid"]
        root05, manifest05 = stages["05_optimization"]
        frozen, old05 = manifest04["config"], manifest05["config"]
        catalogue = pd.read_parquet(prep / "catalogue.parquet")
        windows = read_json(prep / "preprocessing_report.json")["windows"]
        check_inputs(stages, catalogue, windows)
        release = available(catalogue)
        source02 = stages["02_content"][0]
        content = Content.load(source02, catalogue, release, config["threads"])
        factors = Factors(stages["03_mf"][0], release)
        legacy = Retrieval(Hybrid(catalogue, content, factors, frozen), prep, windows["base_train"]["last"], old05)
        engine = FastRetriever(legacy, config)
        builder, cohort = FeatureBuilder(engine), Cohorts(legacy)
        settings = dict(specs=read_json(root05 / "selected_configurations.json"), schemas=read_json(root05 / "ranker_schemas.json"))
        frozen_metrics = read_json(root05 / "heldout_benchmarks.json")
        for mode in MODES:
            legacy_four = frozen_metrics["frozen"][mode]
            legacy_five = frozen_metrics["test"][mode]["native"]["optimized_lightgbm"]
            print(f"{mode}: saved 04/05 NDCG@10 {legacy_four['ndcg10']:.5f}/{legacy_five['quality']['ndcg10']:.5f}",
                  flush=True)
        write_json(path / "frozen_references.json", frozen_metrics)
        phases["cold_start_and_static_indexes_s"] = round(time.perf_counter() - start, 2)
        initial_cpu, control_files, compatible_controls = {}, {}, {}
        for mode in MODES:
            initial_cpu[mode], control_files[mode], compatible_controls[mode] = load_models(
                engine, {"04": root04, "05": root05}, settings, mode, prep, frozen, old05, config, path, skipped)
        phases["cold_initialization_with_models_s"] = round(time.perf_counter() - start, 2)
        sweep, overlaps, frontiers, specs_by_mode, tries, validation_rows, report, cold, latency, selected_models = (
            {} for _ in range(10))
        start_ann = time.perf_counter()
        with threadpool_limits(limits=config["threads"]):
            validation_data = {mode: contexts(engine, prep, mode, "validation", frozen, config,
                                              config["rank_validation_queries"], old05) for mode in MODES}
            ann_checkpoint = checkpoint / "ann.json"
            if config["resume"] and ann_checkpoint.exists():
                saved = read_json(ann_checkpoint)
                for name, expected in saved["indexes"].items():
                    if sha256(checkpoint / name) != expected:
                        raise ValueError("ANN checkpoint index failed SHA-256 verification.")
                    shutil.copy2(checkpoint / name, path / name)
                ann, ann_choice = saved["rows"], saved["choice"]
                skipped.extend(saved["skipped"])
                restore_ann(engine, ann_choice, path)
                print("06 restored ANN screening checkpoint", flush=True)
            else:
                ann_queries = [(query, val[1].get(query.user)) for val in validation_data.values()
                               for query in stratified([q for q in val[0] if q.anchors or q.user in val[1]],
                                                       config["ann_queries_per_mode"], config["seed"])]
                ann, ann_choice = ann_sweep(engine, ann_queries, (source02 / "semantic.faiss").stat().st_size,
                                            config, path, skipped)
                indexes = {}
                for file in (path / "ann_selected.faiss", path / "ann_selected_ids.npy"):
                    if file.exists():
                        shutil.copy2(file, checkpoint / file.name)
                        indexes[file.name] = sha256(file)
                write_json(ann_checkpoint, {"rows": ann, "choice": ann_choice, "indexes": indexes, "skipped": skipped})
            phases["ann_screen_s"] = round(time.perf_counter() - start_ann, 2)
            save_table(path, "faiss_benchmark", ann)
            for mode in MODES:
                begin = time.perf_counter()
                val, histories, old, history_s = validation_data[mode]
                pipe = Pipelines(engine, builder, settings["specs"][mode], *initial_cpu[mode])
                screening = stratified(val, config["screen_queries"], config["seed"] + 9)
                stage_config = {**config, "legacy05_budget": settings["specs"][mode]["k"]}
                screen_checkpoint = checkpoint / f"{mode}_screen.json"
                if config["resume"] and screen_checkpoint.exists():
                    cached = read_json(screen_checkpoint)
                    sweep[mode], overlaps[mode], frontiers[mode], short, screen_rows, batching[mode] = (
                        cached[key] for key in ("rows", "overlaps", "frontier", "shortlist", "raw", "batching"))
                    print(f"06 restored {mode} retrieval sweep", flush=True)
                else:
                    sweep[mode], overlaps[mode], frontiers[mode], short, screen_rows, batching[mode] = screen(
                        engine, mode, screening, histories, cohort,
                        old04=lambda query: pipe.retrieve("04", query, None, None, {})[0],
                        old05=lambda query: pipe.retrieve("05", query, None, old.get(query.user), {})[0],
                        config=stage_config)
                    write_json(screen_checkpoint, {"rows": sweep[mode], "overlaps": overlaps[mode],
                        "frontier": frontiers[mode], "shortlist": short, "raw": screen_rows, "batching": batching[mode]})
                raw_screen.extend({**row, "mode": mode} for row in screen_rows)
                quality_probe = stratified(val, config["shortlist_queries"], config["seed"] + 10)
                shortlist = {}
                for spec in short:
                    measured = evaluate(pipe, [("06", "04")], quality_probe, histories, old, spec, cohort)
                    shortlist[spec["name"]] = summarize(measured["06+04"], cohort)
                chosen = max(short, key=lambda spec: (shortlist[spec["name"]]["ndcg10"],
                             shortlist[spec["name"]]["candidate_recall"], -spec["k"]))
                specs_by_mode[mode] = chosen
                print(f"06 {mode} retrieval shortlist winner {chosen['name']}", flush=True)
                selected_screen = next(row for row in sweep[mode] if row["name"] == chosen["name"])
                ablations[mode] = source_ablation(engine, mode, chosen, screening, histories, old, cohort, config)
                training, train_history, _, train_history_s = contexts(engine, prep, mode, "rank_train", frozen, config,
                                                                        config["rank_train_queries"])
                model_file = path / f"{mode}_challenger_lightgbm.txt"
                rank_checkpoint = checkpoint / f"{mode}_{chosen['name']}_rank.json"
                train_checkpoint_model = checkpoint / f"{mode}_{chosen['name']}_model.txt"
                if config["resume"] and rank_checkpoint.exists():
                    saved = read_json(rank_checkpoint)
                    if sha256(train_checkpoint_model) != saved["sha256"]:
                        raise ValueError("Ranker checkpoint failed SHA-256 verification.")
                    shutil.copy2(train_checkpoint_model, model_file)
                    pipe.models["06"] = lgb.Booster(model_file=str(model_file))
                    trial, tries[mode] = saved["selected"], saved["trials"]
                    print(f"06 restored {mode} ranking trials", flush=True)
                else:
                    trained = groups(builder, training, train_history, chosen)
                    validated = groups(builder, val, histories, chosen)
                    try:
                        (trial, pipe.models["06"]), tries[mode] = fit06(builder, trained, validated, val, config)
                        pipe.models["06"].save_model(str(model_file))
                        shutil.copy2(model_file, train_checkpoint_model)
                        write_json(rank_checkpoint, {"selected": trial, "trials": tries[mode], "sha256": sha256(model_file)})
                    except ValueError as error:
                        if "No candidate group" not in str(error):
                            raise
                        trial = None
                        tries[mode] = []
                        skipped.append({"experiment": f"{mode} challenger training", "status": "skipped", "reason": str(error)})
                    del trained, validated
                pairs = [pair for pair in PAIRS if pair[1] != "06" or pipe.models["06"] is not None]
                rows = evaluate(pipe, pairs, val, histories, old, chosen, cohort)
                summaries = {name: summarize(items, cohort) for name, items in rows.items()}
                selection[mode] = model_selection(rows, summaries, chosen,
                    selected_screen["p95_ms"] <= config["retrieval_budget_ms"], config)
                selection[mode]["controls_are_frozen"] = compatible_controls[mode]
                pick = selection[mode]["selected"]
                rank_kind = pick.split("+")[1]
                selected_path = path / f"{mode}_selected_lightgbm.txt"
                original = control_files[mode][rank_kind] if rank_kind in {"04", "05"} else model_file
                shutil.copy2(original, selected_path)
                selected_models[mode] = {"source": rank_kind, "sha256": sha256(selected_path),
                                         "original_frozen": compatible_controls[mode].get(rank_kind, False),
                                         "feature_names": pipe.models[rank_kind].feature_name(),
                                         "challenger_feature_names": pipe.models["06"].feature_name() if pipe.models["06"] else None}
                validation_rows[mode] = {"shortlist": shortlist, "ranker_trial": trial, "validation_selection": selection[mode]}
                phases[f"{mode}_validation_s"] = round(time.perf_counter() - begin, 2)
                phases[f"{mode}_validation_history_io_s"] = history_s
                phases[f"{mode}_training_history_io_s"] = train_history_s
            # All selection decisions and retained models are frozen before the first test query is loaded.
            write_json(path / "model_selection.json", selection)
            write_json(path / "ranking_configurations.json", validation_rows)
            write_json(path / "retrieval_configurations.json", {"semantic": ann_choice, "modes": specs_by_mode,
                                                                "pareto": frontiers})
            write_json(path / "feature_schemas.json", {"selected": selected_models, "06_available_features": list(FEATURES06),
                                                      "legacy05_source_budget": settings["specs"]})
            for mode in MODES:
                begin = time.perf_counter()
                test, history, old, io_s = contexts(engine, prep, mode, "test", frozen, config, legacy05=old05)
                file = path / f"{mode}_challenger_lightgbm.txt"
                model = lgb.Booster(model_file=str(file)) if tries[mode] else None
                pipe = Pipelines(engine, builder, settings["specs"][mode], *initial_cpu[mode], model)
                chosen = specs_by_mode[mode]
                pairs = [pair for pair in PAIRS if pair[1] != "06" or model is not None]
                with memory_sample() as peak:
                    rows = evaluate(pipe, pairs, test, history, old, chosen, cohort, matched=True)
                metrics = {name: summarize(items, cohort) for name, items in rows.items()}
                stats = paired_report(rows, config["seed"], config["bootstrap_draws"])
                report[mode] = {"metrics": metrics, "paired": stats, "test_memory": peak,
                                "selection": selection[mode]["selected"], "controls_are_frozen": compatible_controls[mode]}
                for method, items in rows.items():
                    raw.extend({**item, "slices": list(item["slices"]), "mode": mode, "pipeline": method} for item in items)
                measured = stratified(test, config["latency_queries"], config["seed"] + 2)
                approaches = dict.fromkeys(("04+04", "05+05", selection[mode]["selected"], "06+06" if model else "06+04"))
                latency[mode] = {name: latency_requests(pipe, tuple(name.split("+")), measured, history, old, chosen, config)
                                 for name in approaches}
                cold[mode] = functional(pipe, mode, chosen, config, ("06", "06" if model else "04"))
                phases[f"{mode}_test_s"] = round(time.perf_counter() - begin, 2)
                phases[f"{mode}_test_history_io_s"] = io_s
        for name in ("tmdb_id_map.parquet", "movielens_id_map.parquet"):
            shutil.copy2(prep / name, path / name)
        catalogue[["movie_id", "key", "in_tmdb", "in_movielens", "is_indian"]].to_parquet(
            path / "canonical_movie_ids.parquet", index=False, compression="zstd")
        pd.DataFrame(raw).to_parquet(path / "query_level_metrics.parquet", index=False, compression="zstd")
        pd.DataFrame(raw_screen).to_parquet(path / "validation_retrieval_per_query.parquet", index=False, compression="zstd")
        save_table(path, "candidate_retrieval_benchmark", [{"mode": mode, **row} for mode in MODES for row in sweep[mode]])
        save_table(path, "reranking_benchmark", [{"mode": mode, "pipeline": name, **row}
                                                for mode in MODES for name, row in report[mode]["metrics"].items()])
        write_json(path / "end_to_end_results.json", report)
        write_json(path / "statistical_analysis.json", {mode: report[mode]["paired"] for mode in MODES})
        write_json(path / "cold_start.json", {mode: {name: row["slices"] for name, row in report[mode]["metrics"].items()}
                                            for mode in MODES})
        write_json(path / "cross_dataset.json", cold)
        write_json(path / "latency.json", {"protocol": "Warm resident indexes; per-query actual budgets. Input history is provided as request context.",
                                         "per_mode": latency, "phase_seconds": phases, "retrieval_screen_batching": batching})
        write_json(path / "ablations.json", {"sources": ablations, "source_overlap": overlaps, "ranker_trials": tries,
                                            "cache_and_vectorization": latency, "ann": ann})
        memory_info = psutil.virtual_memory()
        environment = dict(python=sys.version.split()[0], os=platform.platform(), machine=platform.machine(),
                           logical_cpus=os.cpu_count(), physical_memory_bytes=memory_info.total,
                           available_memory_at_report_bytes=memory_info.available,
                           accelerator=engine.accelerator_note, faiss_build=faiss.get_compile_options(),
                           libraries=versions())
        memory = dict(phase_seconds=phases, bytes_by_loaded_model_and_index={
            **{f"04_{mode}": (root04 / f"{mode}_lightgbm.txt").stat().st_size for mode in MODES},
            **{f"05_{mode}": (root05 / f"{mode}_optimized_lightgbm.txt").stat().st_size for mode in MODES},
            "semantic_index": ann_choice["size_bytes"]}, test={mode: report[mode]["test_memory"] for mode in MODES},
            selected_models={mode: (path / f"{mode}_selected_lightgbm.txt").stat().st_size for mode in MODES})
        write_json(path / "memory_and_storage.json", memory)
        write_json(path / "reproducibility.json", {"experiment_signature": signature, "notebook_code": code_signature,
                   "upstream_manifest_sha256": hashes, "environment": environment, "seed": config["seed"],
                   "optimization": config, "frozen_query_config": frozen, "skipped": skipped})
        figures(path, frozen_metrics, report, selection, sweep, frontiers, ann, overlaps, ablations, latency)
        engineering_report(path, audit, report, selection, specs_by_mode, ann_choice, skipped, config)
        counts = {mode: {"retrieval": len(sweep[mode]), "ranker_trials": len(tries[mode]),
                         "test_combinations": len(report[mode]["metrics"])} for mode in MODES}
        compact = {mode: {"selected": selection[mode]["selected"],
                          "validation": {name: {key: item[key] for key in ("ndcg10", "candidate_recall", "queries", "latency")}
                                         for name, item in selection[mode]["validation"].items()},
                          "heldout": {name: {key: item[key] for key in ("ndcg10", "candidate_recall", "queries", "latency")}
                                      for name, item in report[mode]["metrics"].items()}} for mode in MODES}
        manifest = verify_publish(path, config, dict(experiment_signature=signature, identity=origin["identity"],
            datasets=origin["datasets"], upstream_manifest_sha256=hashes, notebook_code_sha256=code_signature,
            environment=environment, seed=config["seed"], experiments=counts, ann_experiments=len(ann),
            selected_configurations={"ann": ann_choice, "retrieval": specs_by_mode, "rankers": selected_models},
            metrics=compact, skipped_experiments=skipped, elapsed_s=round(time.perf_counter() - start, 2)), work)
        return manifest["metrics"]
    except BaseException as error:
        existing = path / "manifest.json"
        if owns_run or not existing.exists():
            write_json(existing, {"stage": STAGE, "status": "failed", "error": type(error).__name__,
                                  "experiment_signature": signature, "skipped_experiments": skipped})
        raise
