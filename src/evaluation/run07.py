"""Verification, development checkpoints, selection and independent test replay."""
import hashlib
import json
import os
import platform
import shutil
from time import perf_counter
from types import SimpleNamespace
from pathlib import Path
import zipfile

import faiss
import lightgbm as lgb
import numpy as np
import pandas as pd
import psutil
from threadpoolctl import threadpool_limits

from src.artifacts import find_stage, require_same_run, read_json, write_json, sha256, versions, SCHEMA
from src.evaluation.run06 import inputs, fingerprint, contexts, model_header_features
from src.evaluation.optimization_run import check_inputs
from src.evaluation.optimization_metrics import Cohorts
from src.evaluation.protocol import available
from src.evaluation.ann06 import restore_ann
from src.evaluation.benchmark06 import stratified
from src.evaluation.benchmark07 import development, equiv, evaluation, functional
from src.evaluation.report07 import render
from src.models.content import Content
from src.models.factorization import Factors
from src.ranking.hybrid import Hybrid, FEATURES
from src.ranking.optimized_retrieval import Retrieval
from src.ranking.retrieval06 import FastRetriever
from src.ranking.ranker06 import FEATURES06
from src.ranking.features07 import Features07, NAMES
from src.ranking.training07 import fit_experiments

STAGE = "07_ranking_optimization"
MODES = ("movie", "personal")


def checked_inputs(cfg, work):
    stages, hashes = inputs(cfg, work)
    override = cfg["input_overrides"].get("06_optimization")
    roots = [Path(override)] if override else [Path(cfg["input_root"]), work / "06_optimization"]
    needed = ("retrieval_configurations.json", "feature_schemas.json", "model_selection.json",
              "end_to_end_results.json", "canonical_movie_ids.parquet", "reproducibility.json")
    root, six = find_stage("06_optimization", needed, roots, verify=True)
    require_same_run(stages["01_preprocessing"][1], six)
    if hashes != six["upstream_manifest_sha256"] or (not cfg["smoke"] and six["config"]["smoke"]):
        raise ValueError("Attach the exact upstream versions used by Notebook 06 and full outputs for a full run.")
    stages["06_optimization"] = root, six
    hashes["06_optimization"] = sha256(root / "manifest.json")
    for folder, manifest in stages.values():
        for item in manifest["artifacts"]:
            file = folder / item["filename"]
            if file.parent != folder or file.stat().st_size != item["bytes"] or sha256(file) != item["sha256"]:
                raise ValueError(f"Source artifact failed verification: {file.name}")
    return stages, hashes


def build_contexts(stages, config, skipped):
    prep = stages["01_preprocessing"][0]
    root04, four = stages["04_hybrid"]
    root05, five = stages["05_optimization"]
    root06, six = stages["06_optimization"]
    retrieval = read_json(root06 / "retrieval_configurations.json")
    saved = read_json(root06 / "feature_schemas.json")["selected"]
    schema05 = read_json(root05 / "ranker_schemas.json")
    spec05 = read_json(root05 / "selected_configurations.json")
    catalogue = pd.read_parquet(prep / "catalogue.parquet")
    mapping = pd.read_parquet(root06 / "canonical_movie_ids.parquet", columns=["movie_id", "key"])
    if not np.array_equal(mapping.movie_id, catalogue.movie_id) or not np.array_equal(mapping.key, catalogue.key):
        raise ValueError("Canonical IDs and keys differ from the Notebook 06 mapping.")
    windows = read_json(prep / "preprocessing_report.json")["windows"]
    check_inputs(stages, catalogue, windows)
    release = available(catalogue)
    content = Content.load(stages["02_content"][0], catalogue, release, config["threads"])
    factors = Factors(stages["03_mf"][0], release)
    base = Hybrid(catalogue, content, factors, four["config"])
    legacy = Retrieval(base, prep, windows["base_train"]["last"], {**five["config"], "use_gpu": False})
    engine = FastRetriever(legacy, {**six["config"], "faiss_device": "cpu"})
    restore_ann(engine, retrieval["semantic"], root06)
    features = Features07(engine)
    cohort = Cohorts(legacy)
    cohort.catalogue_group.update(indian=catalogue.is_indian.to_numpy(), missing_overview=~engine.has_overview,
                                  has_factor=~cohort.cold)
    segments = dict(indian_targets=catalogue.is_indian.to_numpy(), missing_overview_targets=~engine.has_overview,
                    with_factor_targets=~cohort.cold, movielens_only_targets=base.in_movielens & ~base.in_tmdb,
                    shared_targets=base.in_movielens & base.in_tmdb)
    result = {}
    for mode in MODES:
        files = {"04": root04 / f"{mode}_lightgbm.txt", "05": root05 / f"{mode}_optimized_lightgbm.txt",
                 "06": root06 / f"{mode}_challenger_lightgbm.txt"}
        expected = {"04": list(FEATURES), "05": schema05[mode]["feature_names"],
                    "06": saved[mode]["challenger_feature_names"]}
        models = {}
        for stage, file in files.items():
            if not file.exists() or model_header_features(file) != expected[stage]:
                raise ValueError(f"Cannot establish frozen {mode} Notebook {stage} feature order.")
            models[stage] = lgb.Booster(model_file=str(file))
        if not set(expected["06"]) <= set(FEATURES06):
            raise ValueError("Unknown Notebook 06 features.")
        result[mode] = SimpleNamespace(mode=mode, models=models, cfg=config, engine=engine, cohort=cohort,
                                      legacy=features.legacy, features=features, segments=segments, skipped=skipped,
                                      spec=retrieval["modes"][mode], spec05=spec05[mode], depth05=spec05[mode]["k"])
    return result, retrieval


def choose(ctx, report, checks):
    metrics = report["metrics"]
    quality = max(metrics, key=lambda name: metrics[name]["ndcg10"])
    costs, qualified = {}, []
    for name, item in metrics.items():
        label = name.split("/")[1]
        if label == "content_fallback":
            label = "single"
        if label in {"original05", "fast05"}:
            label = "05"
        size = len(ctx.models[label].model_to_string().encode()) if label in ctx.models else 0
        if label.startswith("stage2_") and hasattr(ctx.first, "model_to_string"):
            size += len(ctx.first.model_to_string().encode())
        ci = report["comparisons"][name]["04/04"]["ndcg10"]["ci95"]
        within = item["p95"] <= ctx.cfg["max_p95_ms"]
        reliable = ci[0] > 0 and name != "04/04"
        functional_ok = checks[name]["valid"]
        costs[name] = dict(bytes=size, within_budget=within, preferred=item["p95"] <= ctx.cfg["preferred_p95_ms"],
                           supported_improvement=reliable, functional=functional_ok)
        if within and reliable and functional_ok:
            qualified.append(name)
    preferred = [n for n in qualified if costs[n]["preferred"]]
    candidates = preferred or qualified
    selected = max(candidates, key=lambda n: (metrics[n]["ndcg10"], metrics[n]["shortlist_recall"],
                   -metrics[n]["p95"], -costs[n]["bytes"])) if candidates else "04/04"
    return dict(selected=selected, quality_leader=quality, supported_challenger=bool(candidates),
                budget_compliant=costs[selected]["within_budget"], constraints=costs)


def model_key(name):
    label = name.split("/")[1]
    return {"original05": "05", "fast05": "05", "content_fallback": "single"}.get(label, label)


def develop(ctx, train, val, folder):
    print(f"{ctx.mode}: diagnose train and validation before fitting", flush=True)
    tr, injected, previous_pools, train_diag = development(ctx, train, "rank_train")
    va, _, _, val_diag = development(ctx, val, "validation")
    probe = stratified(val[0], ctx.cfg["equivalence_queries"], ctx.cfg["seed"])
    equivalence = equiv(ctx, probe, val[1], val[2])
    write_json(folder / f"{ctx.mode}_diagnostics.json", {"training": train_diag, "validation": val_diag})
    write_json(folder / f"{ctx.mode}_legacy_equivalence.json", equivalence)
    trials = fit_experiments(ctx, tr, va, injected, previous_pools, train[1], val[1])
    del tr, va, injected, previous_pools
    methods = ["04/04", "04/original05", "06/06", "06/original05", "06/popularity",
               "06/light", "06/single", "06/hard", "06/cold", "06/content_fallback"]
    if equivalence["passed"]:
        methods.extend(["04/fast05", "06/fast05"])
    else:
        ctx.skipped.append({"mode": ctx.mode, "experiment": "fast05", "reason": "Feature equivalence failed"})
    methods.extend(f"06/stage2_{k}" for k in trials["shortlist_sizes"])
    validation = evaluation(ctx, methods, val, "validation", folder)
    checks = {name: functional(ctx, name) for name in methods}
    selection = choose(ctx, validation, checks)
    shortlist = [name for name in methods if "/stage2_" in name]
    winner = max(shortlist, key=lambda n: validation["metrics"][n]["ndcg10"]) if shortlist else None
    finalists = [n for n in methods if n not in shortlist or n in (winner, selection["selected"])]
    files = {}
    first = ctx.first
    if isinstance(first, lgb.Booster):
        ctx.models["first"] = first
        first = {"model": "first"}
    for name, model in ctx.models.items():
        file = folder / f"{ctx.mode}_{name}.txt"
        model.save_model(str(file))
        files[name] = dict(filename=file.name, features=model.feature_name(), bytes=file.stat().st_size)
    chosen_key = model_key(selection["selected"])
    if chosen_key in files:
        shutil.copy2(folder / files[chosen_key]["filename"], folder / f"{ctx.mode}_selected_ranker.txt")
    write_json(folder / f"{ctx.mode}_trials.json", trials)
    write_json(folder / f"{ctx.mode}_validation.json", validation)
    write_json(folder / f"{ctx.mode}_functional.json", checks)
    return dict(selection=selection, models=files, first=first, finalists=finalists,
                trials=len(trials["trials"]), validation_count=len(methods), skipped=list(ctx.skipped))


def write_checkpoint(folder, name, signature, state):
    files = {file.name: sha256(file) for file in folder.glob(f"{name}_*")
             if file.is_file() and not file.name.endswith("_test_queries.parquet")}
    if name.startswith("test_"):
        raw = folder / f"{name.removeprefix('test_')}_test_queries.parquet"
        files[raw.name] = sha256(raw)
    write_json(folder / f"checkpoint_{name}.json", dict(signature=signature, files=files, state=state))


def restore(folder, name, signature, resume):
    file = folder / f"checkpoint_{name}.json"
    if not resume or not file.exists():
        return None
    record = read_json(file)
    if record["signature"] != signature or any(sha256(folder / key) != expected for key, expected in record["files"].items()):
        raise ValueError(f"Checkpoint signature or file hash mismatch for {name}.")
    print(f"Restored verified {name} checkpoint", flush=True)
    return record["state"]


def verify_archive(archive, manifest):
    with zipfile.ZipFile(archive) as bundle:
        if json.loads(bundle.read("manifest.json")) != manifest:
            raise ValueError("Archived manifest mismatch.")
        for item in manifest["artifacts"]:
            with bundle.open(item["filename"]) as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != item["sha256"] or bundle.getinfo(item["filename"]).file_size != item["bytes"]:
                raise ValueError(f"Failed archived artifact verification for {item['filename']}")


def publish(folder, work, state):
    archive = work / f"{STAGE}.zip"
    temp = work / f".{STAGE}.zip.tmp"
    artifacts = [dict(filename=f.name, bytes=f.stat().st_size, sha256=sha256(f)) for f in sorted(folder.iterdir())
                 if f.is_file() and f.name != "manifest.json" and not f.name.endswith(".tmp")]
    complete = {**state, "artifacts": artifacts, "archive": archive.name, "status": "complete"}
    payload = json.dumps(complete, indent=2, allow_nan=False, default=str).encode()
    with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as bundle:
        for item in artifacts:
            bundle.write(folder / item["filename"], item["filename"])
        bundle.writestr("manifest.json", payload)
    verify_archive(temp, json.loads(payload))
    temp.replace(archive)
    write_json(folder / "manifest.json", complete)


def run07(work, config, source_code, audit):
    start = perf_counter()
    work = Path(work)
    folder = work / STAGE
    folder.mkdir(exist_ok=True)
    stages, hashes = checked_inputs(config, work)
    code_hash = hashlib.sha256(source_code.encode()).hexdigest()
    signature = fingerprint(config, hashes, code_hash)
    manifest_file = folder / "manifest.json"
    if manifest_file.exists():
        prior = read_json(manifest_file)
        if prior["signature"] != signature:
            raise ValueError("This folder contains another experiment. Set work_root to a fresh directory.")
        if prior["status"] == "complete":
            find_stage(STAGE, [f["filename"] for f in prior["artifacts"]], [folder], verify=True)
            verify_archive(work / prior["archive"], prior)
            return prior["metrics"]
    prep, origin = stages["01_preprocessing"]
    state = dict(schema=SCHEMA, stage=STAGE, signature=signature, config=config, identity=origin["identity"],
                 datasets=origin["datasets"], upstream_manifest_sha256=hashes, code_sha256=code_hash,
                 config_sha256=hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(),
                 status="running", seed=config["seed"], smoke=config["smoke"], skipped=[],
                 hardware=dict(platform=platform.platform(), logical_cpus=os.cpu_count(), ram=psutil.virtual_memory().total,
                               faiss=faiss.get_compile_options(), gpu_count=faiss.get_num_gpus() if hasattr(faiss, "get_num_gpus") else 0,
                               execution="CPU"), software=versions(), planned=dict(modes=MODES,
                 shortlists=config["shortlists"], negative_caps=config["negative_caps"], searches=config["trials"]))
    write_json(manifest_file, state)
    try:
        with threadpool_limits(limits=config["threads"]):
            contexts07, retrieval = build_contexts(stages, config, state["skipped"])
            state["initialization_seconds"] = perf_counter() - start
            (folder / "ranking_implementation.py.txt").write_text(source_code, encoding="utf-8")
            write_json(folder / "retrieval_and_mappings.json", dict(retrieval=retrieval,
                       mappings="06_optimization/canonical_movie_ids.parquet", upstream_manifest_sha256=hashes,
                       upstream_configs={stage: info["config"] for stage, (_, info) in stages.items()}))
            choices = {}
            for mode, ctx in contexts07.items():
                saved = restore(folder, mode, signature, config["resume"])
                if saved:
                    for key, record in saved["models"].items():
                        ctx.models[key] = lgb.Booster(model_file=str(folder / record["filename"]))
                    ctx.first = ctx.models.get("first", saved["first"])
                    state["skipped"].extend(x for x in saved["skipped"] if x not in state["skipped"])
                else:
                    def data(window, limit):
                        return contexts(ctx.engine, prep, mode, window, stages["04_hybrid"][1]["config"],
                                        config, limit, stages["05_optimization"][1]["config"])
                    saved = develop(ctx, data("rank_train", config["train_queries"]),
                                    data("validation", config["validation_queries"]), folder)
                    write_checkpoint(folder, mode, signature, saved)
                choices[mode] = saved
            write_json(folder / "frozen_selection.json", choices)
            state["selection_sha256"] = sha256(folder / "frozen_selection.json")
            print("Both configurations frozen. Evaluating original held-out queries.", flush=True)
            test_reports = {}
            for mode, ctx in contexts07.items():
                key = f"test_{mode}"
                saved_test = restore(folder, key, signature, config["resume"])
                if saved_test and saved_test["selection"] == state["selection_sha256"]:
                    test_reports[mode] = read_json(folder / f"{key}_evaluation.json")
                    continue
                test = contexts(ctx.engine, prep, mode, "test", stages["04_hybrid"][1]["config"],
                                config, legacy05=stages["05_optimization"][1]["config"])
                result = evaluation(ctx, choices[mode]["finalists"], test, "test", folder)
                test_reports[mode] = result
                write_json(folder / f"{key}_evaluation.json", result)
                write_checkpoint(folder, key, signature, {"selection": state["selection_sha256"]})
            six = read_json(stages["06_optimization"][0] / "end_to_end_results.json")
            write_json(folder / "frozen_benchmarks.json", six)
            state["metrics"] = render(folder, audit, test_reports, choices, six, config)
            state.update(elapsed_seconds=perf_counter() - start, selected={m: r["selection"] for m, r in choices.items()},
                         completed={m: dict(trials=r["trials"], validation=r["validation_count"], heldout=len(r["finalists"]))
                                    for m, r in choices.items()}, failed=[])
            publish(folder, work, state)
            return state["metrics"]
    except BaseException as exc:
        write_json(manifest_file, {**state, "status": "failed", "failed": [str(exc)]})
        raise
