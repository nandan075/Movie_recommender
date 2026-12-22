"""Immutable input discovery and verified assembly from existing notebook outputs."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import shutil
import tempfile
import zipfile

from src.artifacts import SCHEMA, read_json, require_same_run, sha256, write_json

STAGES = ("01_preprocessing", "02_content", "03_mf", "04_hybrid", "05_optimization",
          "06_optimization", "07_ranking_optimization")
FINAL = "08_final_models"


def verify(root, entries):
    root = Path(root)
    seen = set()
    for r in entries:
        name = r["filename"]
        path = root / name
        if (name in seen or not path.resolve().is_relative_to(root.resolve()) or
                not path.is_file() or path.stat().st_size != r["bytes"] or sha256(path) != r["sha256"]):
            raise ValueError(f"Invalid, missing or corrupt artifact: {name}")
        seen.add(name)
    return seen


def locate(stage, roots, temporary):
    """Prefer mounted folders. ZIP-only inputs are streamed into temporary storage."""
    directories, archives = set(), set()
    for root in map(Path, roots):
        if root.is_file():
            archives.add(root.resolve())
            continue
        directories.update(p.parent.resolve() for p in root.rglob("manifest.json") if p.parent.name == stage)
        archives.update(p.resolve() for p in root.rglob(stage + ".zip"))
        if (root / "manifest.json").exists() and read_json(root / "manifest.json").get("stage") == stage:
            directories.add(root.resolve())
    if len(directories) == 1:
        return directories.pop()
    if directories or len(archives) != 1:
        raise ValueError(f"Attach one {stage} output or set input_overrides for this stage.")
    out = Path(temporary) / stage
    out.mkdir()
    with zipfile.ZipFile(archives.pop()) as source:
        for item in source.infolist():
            name = item.filename.removeprefix(stage + "/")
            if item.is_dir():
                continue
            if not name or Path(name).name != name or ":" in name or "\\" in name:
                raise ValueError("Expected a flat stage archive")
            with source.open(item) as r, (out / name).open("xb") as w:
                shutil.copyfileobj(r, w, 2**20)
    return out


def validated_stage(path, stage):
    info = read_json(path / "manifest.json")
    if (info.get("schema"), info.get("stage"), info.get("status")) != (SCHEMA, stage, "complete"):
        raise ValueError(f"Invalid {stage} manifest")
    if any(Path(r["filename"]).name != r["filename"] for r in info["artifacts"]):
        raise ValueError("Unexpected nested artifact")
    verify(path, info["artifacts"])
    return info


@contextmanager
def inputs(config, work):
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        paths, manifests, hashes = {}, {}, {}
        for name in STAGES:
            override = config["input_overrides"].get(name)
            roots = [override] if override else [config["input_root"], work / name, work / (name + ".zip")]
            path = locate(name, roots, tmp)
            info = validated_stage(path, name)
            if not config["smoke"] and (info["config"]["smoke"] or info["identity"]["smoke"]):
                raise ValueError("Use full inputs for full validation.")
            if name in STAGES[4:] and info["upstream_manifest_sha256"] != hashes:
                raise ValueError(f"{name} requires different upstream versions.")
            paths[name], manifests[name] = path, info
            hashes[name] = sha256(path / "manifest.json")
            print("Verified", name, len(info["artifacts"]), "files", flush=True)
        require_same_run(*manifests.values())
        yield paths, manifests, hashes


def bundle_files(paths, manifests, config):
    one, two, three, four, _, six, seven = STAGES
    required = {
        one: ["catalogue.parquet", "base_train.parquet", "preprocessing_report.json"],
        two: ["embeddings.npy", "semantic.faiss", "embedding_movie_ids.npy", "tfidf.npz"],
        three: ["mf_factors.npz"], four: ["personal_lightgbm.txt"],
        six: ["canonical_movie_ids.parquet", "retrieval_configurations.json"],
        seven: ["frozen_selection.json", "retrieval_and_mappings.json", config["ranker"]]
    }
    if config["ann"]["kind"] in ("hnsw", "ivf"):
        required[six].extend(["ann_selected.faiss", "ann_selected_ids.npy"])
    if isinstance(config["first"], dict) and "model" in config["first"]:
        required[seven].append("movie_first.txt")
    if not config["fixture"]:
        required[seven].append("movie_selected_ranker.txt")
    entries = []
    for stage, names in required.items():
        records = {r["filename"]: r for r in manifests[stage]["artifacts"]}
        for name in names:
            entries.append({**records[name], "filename": stage + "/" + name})
    return entries


def source_digest(source):
    return hashlib.sha256(source.strip().replace("\r\n", "\n").encode()).hexdigest()


def assemble(inputs_root, validation, destination, *, allow_smoke=False):
    """Construct an independent bundle without overwriting a previous release."""
    dest = Path(destination)
    if dest.exists():
        raise FileExistsError(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        output = locate(FINAL, [validation], tmp)
        report = validated_stage(output, FINAL)
        if report["smoke"] and not allow_smoke:
            raise ValueError("Smoke results cannot be released")
        if not {"assembly.json", "evaluation_summary.json", "model_config.json"} <= {
                r["filename"] for r in report["artifacts"]}:
            raise ValueError("Incomplete assembly inputs")
        plan = read_json(output / "assembly.json")
        root = Path(tmp) / "bundle"
        root.mkdir()
        mounted = {}
        for row in plan["files"]:
            stage, name = row["filename"].split("/")
            if stage not in STAGES or Path(name).name != name or name in ("", ".", "..") or ":" in name:
                raise ValueError("Invalid assembly entry")
            if stage not in mounted:
                folder = locate(stage, [inputs_root], tmp)
                if sha256(folder / "manifest.json") != report["upstream_manifest_sha256"][stage]:
                    raise ValueError(f"Wrong version of {stage}")
                mounted[stage] = folder
                (root / stage).mkdir()
            shutil.copyfile(mounted[stage] / name, root / stage / name)
        files = list(plan["files"])
        for row in report["artifacts"]:
            if row["filename"] in ("model_config.json", "evaluation_summary.json", "feature_schema.json"):
                shutil.copyfile(output / row["filename"], root / row["filename"])
                files.append(row)
        verify(root, files)
        write_json(root / "manifest.json", {**report, "stage": "cinematch", "artifacts": files,
                   "validation_manifest_sha256": sha256(output / "manifest.json")})
        root.rename(dest)
    return dest


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Verify and assemble a private CineMatch release")
    parser.add_argument("inputs_root")
    parser.add_argument("validation")
    parser.add_argument("destination")
    print(assemble(**vars(parser.parse_args())))
