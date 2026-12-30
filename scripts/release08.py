"""Check, assemble and optionally replay the pinned Kaggle run. Run as a module."""

import argparse
import hashlib
import json
import os
import zipfile
from collections import defaultdict
from pathlib import Path

from cinematch import CineMatch
from cinematch.release import COUNT, REFERENCE, approved


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def reference(root, *, summarize=False):
    validation = root / "08_final_models.zip"
    if not validation.is_file():
        raise FileNotFoundError(f"Missing {validation}")
    with zipfile.ZipFile(validation) as z:
        raw = z.read("manifest.json")
        if hashlib.sha256(raw).hexdigest() != REFERENCE:
            raise ValueError("Wrong Notebook 08 archive")
        info = json.loads(raw)
        if len(set(z.namelist())) != len(z.namelist()):
            raise ValueError("Duplicate archive member")
        for row in info["artifacts"]:
            data = z.read(row["filename"])
            if len(data) != row["bytes"] or hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError(row["filename"])
        files = json.loads(z.read("assembly.json"))["files"]
        if summarize:
            import io
            import math
            import statistics

            import pyarrow.parquet as pq

            for mode, policy in info["selection"].items():
                table = pq.read_table(io.BytesIO(z.read(mode + "_test.parquet")))
                rows = [r for r in table.to_pylist() if r["policy"] == policy]
                if len(rows) != 2500 or len({r["query_key"] for r in rows}) != len(rows):
                    raise ValueError("Unexpected reference cohort")
                for r in rows:
                    ids = r["recommended"]
                    if not (
                        len(set(ids)) == len(ids) == len(r["scores"]) == 10
                        and all(0 <= i < COUNT for i in ids)
                        and all(math.isfinite(s) for s in r["scores"])
                    ):
                        raise ValueError("Invalid reference ranking")
                print(
                    mode,
                    policy,
                    len(rows),
                    {
                        k: statistics.mean(r[k] for r in rows)
                        for k in ("ndcg10", "candidate_recall", "hit10")
                    },
                    "cold hits / targets",
                    sum(r["cold_hits"] for r in rows),
                    sum(r["cold_targets"] for r in rows),
                )
    print("Verified 08", info["version"], info["selection"])
    return validation, info, files


def check(root):
    validation, info, files = reference(root)
    groups = defaultdict(list)
    for row in files:
        stage, name = row["filename"].split("/")
        groups[stage].append((name, row))
    errors = []
    for stage, items in groups.items():
        folder = root / stage
        archive = root / (stage + ".zip")
        expected = info["upstream_manifest_sha256"][stage]
        try:
            if (folder / "manifest.json").exists():
                if digest(folder / "manifest.json") != expected:
                    raise ValueError("Manifest mismatch")
                for name, row in items:
                    p = folder / name
                    if p.stat().st_size != row["bytes"] or digest(p) != row["sha256"]:
                        raise ValueError(name)
            elif archive.exists():
                with zipfile.ZipFile(archive) as z:
                    prefix = "" if "manifest.json" in z.namelist() else stage + "/"
                    if hashlib.sha256(z.read(prefix + "manifest.json")).hexdigest() != expected:
                        raise ValueError("Manifest mismatch")
                    for name, row in items:
                        with z.open(prefix + name) as stream:
                            if (
                                z.getinfo(prefix + name).file_size != row["bytes"]
                                or hashlib.file_digest(stream, "sha256").hexdigest()
                                != row["sha256"]
                            ):
                                raise ValueError(name)
            else:
                raise FileNotFoundError(
                    f"Need {folder} or {archive} including manifest.json and "
                    + ", ".join(n for n, _ in items)
                )
            print("Verified", stage, len(items), "runtime files")
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            errors.append(f"{stage}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    return validation, info


def replay(root, validation, info, dest):
    import io
    import tempfile

    import numpy as np
    import pandas as pd
    from threadpoolctl import threadpool_limits

    from src.evaluation.final08 import queries
    from src.evaluation.protocol import metrics_at
    from src.inference.artifacts import locate, verify

    with (
        # The deployment mount and its parent can be read-only to the service user.
        tempfile.TemporaryDirectory() as tmp,
        zipfile.ZipFile(validation) as z,
        threadpool_limits(limits=4),
    ):
        prep = locate("01_preprocessing", [root], tmp)
        if digest(prep / "manifest.json") != info["upstream_manifest_sha256"]["01_preprocessing"]:
            raise ValueError("Replay snapshot mismatch")
        source = json.loads((prep / "manifest.json").read_text(encoding="utf8"))
        records = {r["filename"]: r for r in source["artifacts"]}
        verify(
            prep,
            [records[f"{s}.parquet"] for s in ("base_train", "base_dev", "rank_train", "test")],
        )
        e = CineMatch.from_artifacts(dest)._engine
        for mode in ("movie", "personal"):
            policy = info["selection"][mode]
            saved = pd.read_parquet(io.BytesIO(z.read(mode + "_test.parquet")))
            reference = saved[saved.policy == policy].set_index("query_key")
            cohort = queries(e, prep, info["config"], mode, "test")
            if (
                len(cohort) != len(reference)
                or len(cohort) != 2500
                or not reference.index.is_unique
            ):
                raise ValueError("Reference cohort mismatch")
            if {q.key for q in cohort} != set(reference.index):
                raise ValueError("Historical query keys differ")
            for q in cohort:
                item = reference.loc[q.key]
                r = e.movie(q, "rollback") if mode == "movie" else e.personal(q, 0)
                if (
                    not np.isfinite(r.scores).all()
                    or not np.isfinite(item.scores).all()
                    or not np.array_equal(item.recommended, r.ids)
                    or not np.allclose(r.scores, item.scores, rtol=1e-5, atol=1e-6)
                    or abs(metrics_at(r.ids, q.relevant, 10)[2] - item.ndcg10) > 1e-10
                    or abs(
                        len(q.relevant.intersection(r.pool)) / len(q.relevant)
                        - item.candidate_recall
                    )
                    > 1e-10
                ):
                    raise ValueError(f"{mode} replay failed for query {q.key}")
            print(mode, len(cohort), "rankings, scores and metrics matched")


def release_inventory(root):
    from src.inference.artifacts import verify

    manifest = approved(root)
    entries = manifest["artifacts"] + [
        {
            "filename": "manifest.json",
            "bytes": (root / "manifest.json").stat().st_size,
            "sha256": digest(root / "manifest.json"),
        }
    ]
    verify(root, entries[:-1])
    return {
        "model_version": manifest["version"],
        "catalogue_rows": COUNT,
        "selection": manifest["selection"],
        "identity": manifest["identity"],
        "reviewed_nb08_manifest_sha256": REFERENCE,
        "runtime_files": entries,
        "total_bytes": sum(row["bytes"] for row in entries),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["reference", "check", "assemble", "verify", "replay"])
    parser.add_argument(
        "--inputs",
        type=Path,
        default=Path(os.getenv("KAGGLE_INPUT_DIR", Path.home() / "Downloads")),
    )
    parser.add_argument(
        "--dest", type=Path, default=Path(os.getenv("ARTIFACT_DIR", "artifacts/final"))
    )
    args = parser.parse_args()
    try:
        if args.action == "verify":
            print(json.dumps(release_inventory(args.dest), indent=2))
            return
        if args.action == "reference":
            reference(args.inputs, summarize=True)
            return
        validation, info = check(args.inputs)
        if args.action == "assemble":
            from src.inference.artifacts import assemble

            assemble(args.inputs, validation, args.dest)
            manifest = approved(args.dest)
            print(
                "Verified",
                sum(r["bytes"] for r in manifest["artifacts"]),
                "payload bytes",
                args.dest,
            )
        if args.action == "replay":
            replay(args.inputs, validation, info, args.dest)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
