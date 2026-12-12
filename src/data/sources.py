"""Discover and validate attached Kaggle inputs and the official MovieLens archive."""
import hashlib
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path

from src.artifacts import read_json

import pandas as pd

TMDB = "alanvourch/tmdb-movies-daily-updates"
ML_KAGGLE = "liuweiq/movielens-32m-2023-10"
ML_URL = "https://files.grouplens.org/datasets/movielens/ml-32m.zip"
ML_FILES = {
    "movies.csv": {"movieId", "title", "genres"},
    "ratings.csv": {"userId", "movieId", "rating", "timestamp"},
    "links.csv": {"movieId", "imdbId", "tmdbId"},
}
ML_RELEASE_COUNTS = {"movies.csv": 87_585, "links.csv": 87_585, "ratings.csv": 32_000_204}
ML_MIRROR_MD5 = {
    "links.csv": "8f033867bcb4e6be8792b21468b4fa6e",
    "movies.csv": "0df90835c19151f9d819d0822e190797",
    "ratings.csv": "cf12b74f9ad4b94a011f079e26d4270a",
    "tags.csv": "963bf4fa4de6b8901868fddd3eb54567",
}


def header(path):
    return set(pd.read_csv(path, nrows=0).columns)


def select_tmdb(root):
    named = list(Path(root).rglob("TMDB_all_movies.csv"))
    files = []
    for candidate in named or Path(root).rglob("*.csv"):
        if candidate.stat().st_size == 0:
            continue
        if {"id", "title", "original_language", "overview"} <= header(candidate):
            files.append(candidate)
    if len(files) > 1:
        raise ValueError(f"Multiple compatible TMDB CSVs under {root}: {files}. Set tmdb_csv explicitly.")
    return files[0] if files else None


def select_ml(root):
    folders = []
    for candidate in Path(root).rglob("links.csv"):
        parent = candidate.parent
        if all((parent / name).is_file() and needed <= header(parent / name)
               for name, needed in ML_FILES.items()):
            folders.append(parent)
    if len(folders) > 1:
        raise ValueError(f"Multiple MovieLens releases under {root}: {folders}. Set movielens_root.")
    return folders[0] if folders else None


def download_official(cache):
    cache.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(ML_URL + ".md5", timeout=90) as response:
        match = re.search(r"[a-fA-F0-9]{32}", response.read().decode("ascii"))
        if not match:
            raise ValueError("GroupLens did not return a valid MD5 checksum.")
        expected = match.group().lower()
    archive = cache / "ml-32m.zip"
    if not archive.exists():
        temporary = archive.with_suffix(".part")
        print("Downloading GroupLens MovieLens 32M")
        with urllib.request.urlopen(ML_URL, timeout=90) as response, temporary.open("wb") as stream:
            shutil.copyfileobj(response, stream, length=8 << 20)
        temporary.replace(archive)
    with archive.open("rb") as stream:
        actual = hashlib.file_digest(stream, "md5").hexdigest()
    if actual != expected:
        archive.unlink()
        raise ValueError("MovieLens archive failed the GroupLens checksum. Run again to redownload.")
    root = cache / "ml-32m"
    root.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        for name in (*ML_FILES, "tags.csv", "README.txt"):
            target = root / name
            member = bundle.getinfo(f"ml-32m/{name}")
            if target.exists() and target.stat().st_size == member.file_size:
                continue
            tmp = target.with_suffix(".part")
            with bundle.open(member) as source, tmp.open("wb") as stream:
                shutil.copyfileobj(source, stream, length=8 << 20)
            tmp.replace(target)
    return root, expected


def validate_mirror(root):
    for name, checksum in ML_MIRROR_MD5.items():
        path = root / name
        if name == "tags.csv" and not path.is_file():
            continue
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "md5").hexdigest() != checksum:
                raise ValueError(f"{name} does not match the published MovieLens mirror checksum.")


def discover(config, work):
    root = Path(config["input_root"])
    source = config.get("tmdb_csv")
    tmdb_handle = config.get("tmdb_kaggle_handle") or TMDB
    tmdb_downloaded = False
    if source:
        tmdb = Path(source)
        if not tmdb.is_file() or not {"id", "title", "original_language", "overview"} <= header(tmdb):
            raise ValueError(f"TMDB CSV has the wrong schema or is missing: {tmdb}")
    else:
        attached = [p for p in root.rglob("tmdb-movies-daily-updates") if p.is_dir()]
        tmdb = select_tmdb(attached[0] if len(attached) == 1 else root)
        if tmdb is None:
            import kagglehub
            tmdb = select_tmdb(kagglehub.dataset_download(tmdb_handle))
            tmdb_downloaded = True
        if tmdb is None:
            raise FileNotFoundError(f"Could not locate a compatible CSV in {tmdb_handle}")
    ml_root = config.get("movielens_root")
    ml = select_ml(ml_root or root) if ml_root or not config.get("force_official_movielens") else None
    if ml_root and ml is None:
        raise ValueError(f"Expected a MovieLens release with movies, links and ratings under {ml_root}.")
    md5 = None
    ml_handle = config.get("movielens_kaggle_handle")
    if ml is None and ml_handle and not config.get("force_official_movielens"):
        import kagglehub
        try:
            downloaded = kagglehub.dataset_download(ml_handle)
        except Exception as error:
            print(f"MovieLens KaggleHub download failed ({type(error).__name__}); using GroupLens.")
        else:
            ml = select_ml(downloaded)
            if ml is None:
                print("MovieLens KaggleHub input is incomplete; using GroupLens.")
    if ml is None:
        ml, md5 = download_official(work / ".source-cache")
    mirror = bool(not md5 and not config["smoke"])
    if mirror:
        validate_mirror(ml)
    etl = tmdb.parent / "etl_state.json"
    version = tmdb_handle.split("/versions/")[-1] if tmdb_downloaded and "/versions/" in tmdb_handle else (
        config.get("attached_tmdb_version") or "identified by CSV SHA-256")
    return tmdb, ml, {"tmdb": dict(source=tmdb_handle if tmdb_downloaded else str(tmdb),
                                  version=version, file=tmdb.name, etl=read_json(etl) if etl.is_file() else None),
                      "movielens": dict(release="ml-32m", source=ML_URL if md5 else str(ml),
                                       verified_kaggle_reference=ml_handle if mirror else None,
                                       mirror_checksums_verified=mirror, official_archive_md5=md5)}
