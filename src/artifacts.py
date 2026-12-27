"""Notebook output contracts, provenance and run reporting."""
import hashlib
import importlib.metadata
import json
from pathlib import Path
import random
import shutil
import time
import zipfile
from contextlib import contextmanager

import numpy as np
import psutil

SCHEMA = 1
SPLITS = ("base_train", "base_dev", "rank_train", "validation", "test")
PACKAGES = ("numpy", "pandas", "pyarrow", "scipy", "scikit-learn", "torch",
            "sentence-transformers", "transformers", "faiss-cpu", "lightgbm",
            "kagglehub", "tqdm", "matplotlib", "psutil")


def seed_all(seed):
    random.seed(seed)
    np.random.seed(seed)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(8 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False,
                              default=str), encoding="utf-8")
    tmp.replace(path)


def versions():
    result = {}
    for package in PACKAGES:
        try:
            result[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            continue
    return result


def manifest(path, stage, config, datasets, metrics, identity, status, **extra):
    files = []
    if status == "complete":
        for file in sorted(path.iterdir()):
            if file.is_file() and file.name != "manifest.json":
                files.append(dict(filename=file.name, bytes=file.stat().st_size, sha256=sha256(file)))
    result = dict(schema=SCHEMA, stage=stage, status=status, artifacts=files,
                  config=config, datasets=datasets, metrics=metrics, identity=identity,
                  library_versions=versions(), **extra)
    write_json(path / "manifest.json", result)


@contextmanager
def run_stage(work, stage, config):
    path = Path(work) / stage
    path.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    process = psutil.Process()
    resource = {"start_rss_gib": process.memory_info().rss / 2**30}
    state = dict(datasets={}, metrics={}, identity={})
    archive = path.parent / f"{stage}.zip"
    archive.unlink(missing_ok=True)
    manifest(path, stage, config, **state, status="running")
    try:
        yield path, state
        total = sum(file.stat().st_size for file in path.iterdir() if file.is_file())
        limit = config.get("zip_limit_mib", 0) * 2**20
        make_zip = 0 < total < limit and shutil.disk_usage(path).free > total + 128 * 2**20
        resource["elapsed_s"] = round(time.perf_counter() - start, 2)
        resource["end_rss_gib"] = process.memory_info().rss / 2**30
        if hasattr(process.memory_info(), "peak_wset"):
            resource["process_peak_rss_gib"] = process.memory_info().peak_wset / 2**30
        elif Path("/proc/self/status").is_file():
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmHWM:"):
                    resource["process_peak_rss_gib"] = int(line.split()[1]) / 2**20
        manifest(path, stage, config, **state, status="complete", resources=resource,
                 archive=archive.name if make_zip else "skipped by size limit or free-space check")
        if make_zip:
            with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as bundle:
                for file in sorted(path.iterdir()):
                    if file.is_file():
                        bundle.write(file, file.name)
        print(stage, resource)
    except BaseException as error:
        archive.unlink(missing_ok=True)
        manifest(path, stage, config, **state, status="failed", error=type(error).__name__)
        raise


def find_stage(stage, required, roots, output_handle=None, verify=True):
    manifests = set()
    for root in map(Path, roots):
        manifests.update(p.resolve() for p in root.rglob("manifest.json") if p.parent.name == stage)
        if root.name == stage and (root / "manifest.json").is_file():
            manifests.add((root / "manifest.json").resolve())
    if not manifests and output_handle:
        import kagglehub
        root = Path(kagglehub.notebook_output_download(output_handle))
        return find_stage(stage, required, [root], verify=verify)
    if len(manifests) != 1:
        raise ValueError(f"Expected one {stage} output, found {sorted(map(str, manifests))}. "
                         "Attach the saved notebook output or configure one explicit input root.")
    path = manifests.pop()
    info = read_json(path)
    if (info.get("schema"), info.get("stage"), info.get("status")) != (SCHEMA, stage, "complete"):
        raise ValueError(f"Expected a complete, compatible {stage} manifest at {path}")
    records = {entry["filename"]: entry for entry in info["artifacts"]}
    for name in required:
        file = path.parent / name
        if name not in records or not file.is_file() or file.stat().st_size != records[name]["bytes"]:
            raise ValueError(f"Missing or incomplete artifact: {file}")
        if verify and sha256(file) != records[name]["sha256"]:
            raise ValueError(f"Checksum mismatch: {file}")
    return path.parent, info


def require_same_run(*manifests):
    identities = [info["identity"] for info in manifests]
    if not identities or any(entry != identities[0] for entry in identities[1:]):
        raise ValueError("Inputs must come from the same preprocessing run and mode.")


def identity_for(path, smoke):
    return {"catalogue": sha256(path / "catalogue.parquet"),
            "preprocessing": sha256(path / "preprocessing_report.json"), "smoke": smoke}
