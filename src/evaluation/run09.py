"""Kaggle entry point for validation-only policy search and one sealed replay."""

import hashlib
import json
import tempfile
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

from threadpoolctl import threadpool_limits

from src.artifacts import SCHEMA, read_json, require_same_run, sha256, versions, write_json
from src.evaluation.audit09 import archived_diagnosis, audit, check_window, functional, train
from src.evaluation.benchmark06 import stratified
from src.evaluation.final08 import queries
from src.evaluation.metrics09 import evaluate, paired, replay, summary
from src.evaluation.optimization_metrics import memory_sample
from src.evaluation.report09 import export, failed, publish, select
from src.evaluation.run07 import verify_archive
from src.inference.artifacts import (
    FINAL,
    STAGES,
    bundle_files,
    inputs,
    locate,
    source_digest,
    validated_stage,
)
from src.inference.cold09 import BASE, STAGE, experiments
from src.inference.engine import SCHEMAS, RecommendationEngine

MODES = ("movie", "personal")


def check08(cfg, work, tmp, paths, manifests, hashes, sources):
    override = cfg["input_overrides"].get(FINAL)
    ref = locate(
        FINAL,
        [override] if override else [cfg["input_root"], work / FINAL, work / (FINAL + ".zip")],
        tmp,
    )
    m = validated_stage(ref, FINAL)
    require_same_run(m, *manifests.values())
    if m["upstream_manifest_sha256"] != hashes or (m["smoke"] and not cfg["smoke"]):
        raise ValueError("Need the exact upstream outputs used by Notebook 08")
    if any(sources.get(k) != v for k, v in m["sources"].items()):
        raise ValueError("Notebook 08 source fingerprint mismatch")
    model = read_json(ref / "model_config.json")
    plan = read_json(ref / "assembly.json")
    if (
        sha256(ref / "model_config.json") != m["model_config_sha256"]
        or read_json(ref / "feature_schema.json") != SCHEMAS
        or plan["input_manifests"] != hashes
        or plan["files"] != bundle_files(paths, manifests, model)
    ):
        raise ValueError("Frozen model or input plan mismatch")
    if not m["smoke"]:
        if (
            m["selection"] != {"movie": "rollback", "personal": "sparse_0"}
            or model["policy"] != "rollback"
            or model["sparse_limit"]
            or model["replay_personal"]
        ):
            raise ValueError("Expected Notebook 08 rollback and sparse_0")
        for mode, quality, recall in (("movie", 0.075294, 0.2586), ("personal", 0.214135, 0.1713)):
            r = m["metrics"][mode]
            if (
                r["queries"] != 2500
                or abs(r["ndcg10"] - quality) > 1e-6
                or abs(r["candidate_recall"] - recall) > 0.000051
                or r["cold_hits"]
                or m["config"]["validation_queries"] != 420
            ):
                raise ValueError(f"Unexpected {mode} Notebook 08 metrics")
    hashes[FINAL] = sha256(ref / "manifest.json")
    if not m["smoke"] and hashes[FINAL] != cfg["reference_manifest_sha256"]:
        raise ValueError("Attach the reviewed 08_final_models output. Its manifest digest differs.")
    return ref, m, model, plan


def run09(work, cfg, sources):
    start = perf_counter()
    fingerprints = {k: source_digest(v) for k, v in sources.items()}
    with (
        inputs(cfg, work) as (paths, manifests, hashes),
        tempfile.TemporaryDirectory(dir=work) as tmp,
        threadpool_limits(limits=cfg["threads"]),
    ):
        ref, m, model, plan = check08(cfg, work, tmp, paths, manifests, hashes, fingerprints)
        policies = {mode: experiments(mode) for mode in MODES}
        config = {
            **cfg,
            "experiments": {
                mode: [asdict(p) for p in choices] for mode, choices in policies.items()
            },
        }
        signature = hashlib.sha256(
            json.dumps([hashes, config, fingerprints, versions()], sort_keys=True).encode()
        ).hexdigest()
        if (work / STAGE).exists() or (work / (STAGE + ".zip")).exists():
            prior = validated_stage(work / STAGE, STAGE)
            if not cfg["resume"] or prior["signature"] != signature:
                raise ValueError("Use a fresh working directory for this configuration")
            verify_archive(work / (STAGE + ".zip"), prior)
            print("Verified previous run", prior["signature"])
            return prior
        folder = Path(tmp) / "export"
        folder.mkdir()
        write_json(folder / "experiment_config.json", config)
        with memory_sample() as memory:
            e = RecommendationEngine(paths, model)
            prep = paths[STAGES[0]]
            checks = audit(e, prep)
            print("Catalogue and split checks passed", checks, flush=True)
            checks["prior_routes"] = archived_diagnosis(ref)
            write_json(folder / "data_audit.json", checks)
            frames, features = [], []
            reports = {"validation": {}, "test": {}}
            reproduction = {s: {} for s in reports}
            frozen, models, training, probes = {}, {}, {}, {}
            probes["onboarding"] = dict(
                popular=e.get_popular_movies(),
                preferences=e.recommend_for_new_user(genres=["Action"]),
                favorites=e.recommend_for_new_user(favorites=[0]),
            )
            for kind, items in probes["onboarding"].items():
                ids = [item["movie_id"] for item in items]
                if not ids or len(set(ids)) != len(ids) or (kind == "favorites" and 0 in ids):
                    raise ValueError(f"Invalid onboarding output for {kind}")

            def cohort(mode, split):
                qs = queries(e, prep, m["config"], mode, split)
                return stratified(qs, cfg["smoke_queries"], cfg["seed"]) if cfg["smoke"] else qs

            def report(mode, split, data, choices, model09):
                results = reports[split].setdefault(mode, {})
                for p in choices:
                    frame = data[p.name]
                    frames.append(frame)
                    r = summary(frame, e)
                    r["paired"] = paired(frame, data[BASE], cfg)
                    key = mode + "_" + p.name
                    if key not in probes:
                        probes[key] = functional(e, p, mode, model09, cfg)
                    r["functional"] = probes[key]["valid"] and all(probes["onboarding"].values())
                    results[p.name] = r
                    r["failed"] = failed(
                        mode, r, results[BASE], cfg, split == "test" and not cfg["smoke"]
                    )
                    print(
                        mode,
                        split,
                        p.name,
                        "NDCG",
                        round(r["ndcg10"], 6),
                        "cold hits",
                        r["top10_cold_hits"],
                        "P95",
                        round(r["latency_ms"]["p95_ms"], 2),
                        flush=True,
                    )

            # Verify both reference cohorts before any experiment or training.
            validation = {}
            for mode, choices in policies.items():
                qs = cohort(mode, "validation")
                data = evaluate(e, qs, mode, "validation", choices[:1], None, features)
                reproduction["validation"][mode] = replay(
                    data[BASE], ref, mode, "validation", cfg["smoke"]
                )
                report(mode, "validation", data, choices[:1], None)
                validation[mode] = (qs, data)
            for mode, choices in policies.items():
                qs, data = validation[mode]
                probe = choices[2] if mode == "movie" else choices[1]
                data.update(evaluate(e, qs, mode, "validation", [probe], None, features))
                report(mode, "validation", data, [probe], None)
                models[mode], training[mode] = train(
                    e, prep, mode, cfg, reports["validation"][mode][probe.name]
                )
                sweep = [
                    p
                    for p in choices[1:]
                    if p != probe and (p.scoring != "learned" or models[mode] is not None)
                ]
                data.update(evaluate(e, qs, mode, "validation", sweep, models[mode], features))
                report(mode, "validation", data, sweep, models[mode])
                selected = select(mode, reports["validation"][mode], cfg)
                frozen[mode] = next(p for p in choices if p.name == selected)
                if frozen[mode].scoring == "learned":
                    models[mode].save_model(str(folder / f"{mode}_challenger.txt"))
            decision = {k: asdict(v) for k, v in frozen.items()}
            freeze = folder / "selected_policy.json"
            write_json(freeze, decision)
            digest = sha256(freeze)
            print("Validation freeze", decision, digest, flush=True)
            check_window(prep, "test", checks["windows"]["test"], e)
            heldout = {}
            for mode, p in frozen.items():
                choices = policies[mode][:1] + ([p] if p.name != BASE else [])
                data = evaluate(
                    e, cohort(mode, "test"), mode, "test", choices, models[mode], features
                )
                reproduction["test"][mode] = replay(data[BASE], ref, mode, "test", cfg["smoke"])
                report(mode, "test", data, choices, models[mode])
                results = reports["test"][mode]
                reasons = (
                    results[p.name]["failed"] if p.name != BASE else ["No validation promotion"]
                )
                heldout[mode] = dict(
                    frozen=p.name,
                    metrics=results,
                    passed=not reasons,
                    reasons=reasons,
                    default=BASE,
                    review_required=True,
                )
            if sha256(freeze) != digest:
                raise ValueError("Decision changed after freeze")
            times = export(folder, frames, features, reports, heldout)
        write_json(folder / "functional.json", probes)
        write_json(folder / "training.json", training)
        write_json(
            folder / "latency_benchmark.json",
            dict(
                timings=times,
                memory=memory,
                base_bytes=plan["total_bytes"],
                challenger_bytes=sum(p.stat().st_size for p in folder.glob("*_challenger.txt")),
            ),
        )
        write_json(
            folder / "baseline_metrics.json",
            dict(
                replay=reproduction,
                archived=m["metrics"],
                reproduced={
                    k: {mode: rows[BASE] for mode, rows in v.items()} for k, v in reports.items()
                },
            ),
        )
        write_json(folder / "cold_start_metrics.json", reports)
        write_json(folder / "heldout_evaluation.json", heldout)
        write_json(
            folder / "model_assembly_plan.json",
            dict(
                baseline=plan,
                baseline_version=m["version"],
                default=BASE,
                module="src.inference.cold09.ReviewedEngine",
                validation_sha256=hashes[FINAL],
                review_required=True,
                optional_files=[p.name for p in folder.glob("*_challenger.txt")],
            ),
        )
        state = dict(
            schema=SCHEMA,
            stage=STAGE,
            signature=signature,
            config=config,
            selection=decision,
            selection_sha256=digest,
            identity=m["identity"],
            smoke=cfg["smoke"],
            baseline_version=m["version"],
            upstream_manifest_sha256=hashes,
            library_versions=versions(),
            sources=fingerprints,
            elapsed_seconds=perf_counter() - start,
        )
        publish(folder, work, state)
        return state
