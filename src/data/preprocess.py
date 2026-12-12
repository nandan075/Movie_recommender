"""Build the catalogue union and strictly chronological interaction windows."""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.artifacts import SPLITS, identity_for, sha256, write_json
from src.data.sources import ML_RELEASE_COUNTS, discover

LIST_FIELDS = ("genres", "keywords", "cast", "directors", "countries", "spoken_languages", "tags")
INDIAN_LANGS = {"te", "hi", "ta", "ml", "kn", "bn", "mr", "gu", "pa", "or", "as",
                "ur", "sa", "ks", "ne", "sd", "kok", "mai", "bho", "mni", "sat", "doi"}
ALIASES = {"directors": ("directors", "director", "crew"),
           "countries": ("production_countries", "countries"),
           "spoken_languages": ("spoken_languages",)}


def tokens(value, directors_only=False, separator=None):
    if not isinstance(value, str) or not value.strip():
        return []
    text = value.strip()
    values = None
    if text.startswith(("[", "{")):
        try:
            values = json.loads(text)
        except json.JSONDecodeError:
            try:
                values = ast.literal_eval(text)
            except (ValueError, SyntaxError):
                return []
    if isinstance(values, dict):
        values = [values]
    if isinstance(values, (list, tuple)):
        parts = []
        for entry in values:
            if isinstance(entry, str) and not directors_only:
                parts.append(entry)
            if isinstance(entry, dict) and (not directors_only or entry.get("job") == "Director"):
                parts.append(entry.get("iso_3166_1") or entry.get("iso_639_1") or entry.get("name", ""))
    elif directors_only:
        parts = []
    else:
        parts = text.split(separator or ("|" if "|" in text else ","))
    return list(dict.fromkeys(part.strip() for part in parts
                              if isinstance(part, str) and part.strip().casefold() not in
                              {"", "[]", "(no genres listed)", "nan", "none", "null"}))


def as_ids(values):
    numeric = pd.to_numeric(values, errors="coerce")
    return numeric.where(numeric.between(1, 2**31 - 1) & (numeric % 1 == 0)).astype("Int64")


def load_tmdb(file, config):
    required = ("id", "title", "original_title", "overview", "original_language", "release_date", "imdb_id")
    columns = set(required) | set(LIST_FIELDS) | {alias for group in ALIASES.values() for alias in group}
    parts = []
    raw = 0
    limit = config["smoke_tmdb_rows"] if config["smoke"] else None
    reader = pd.read_csv(file, usecols=lambda col: col in columns, dtype=str,
                         keep_default_na=False, chunksize=config["csv_chunk_rows"], nrows=limit)
    for part in tqdm(reader, desc="TMDB chunks"):
        raw += len(part)
        part["tmdb_id"] = as_ids(part.pop("id"))
        part = part.dropna(subset=["tmdb_id"]).copy()
        result = part[["tmdb_id", "title", "overview", "original_language"]].copy()
        for name in ("original_title", "release_date", "imdb_id"):
            result[name] = part[name] if name in part else ""
        for name in LIST_FIELDS[:-1]:
            names = ALIASES.get(name, (name,))
            source = next((column for column in names if column in part), None)
            separator = "|" if name == "keywords" else None
            result[name] = (part[source].map(lambda value: tokens(value, source == "crew", separator))
                            if source else [[] for _ in range(len(part))])
        result["original_language"] = result["original_language"].str.strip().str.lower()
        result["original_language"] = result["original_language"].where(
            result["original_language"].str.fullmatch(r"[a-z]{2,3}(-[a-z]{2,4})?"), "und").replace("", "und")
        result["title"] = result["title"].str.strip()
        result["original_title"] = result["original_title"].str.strip()
        result["overview"] = result["overview"].str.strip()
        parts.append(result)
    if not parts:
        raise ValueError("TMDB CSV has no records.")
    frame = pd.concat(parts, ignore_index=True)
    if frame.empty:
        raise ValueError("TMDB CSV has no valid movie identifiers.")
    frame["_complete"] = sum(frame[col].str.len().gt(0).astype("int8")
                             for col in ("title", "original_title", "overview", *LIST_FIELDS[:-1]))
    frame = frame.sort_values("_complete", ascending=False, kind="stable")
    return frame.drop_duplicates("tmdb_id").drop(columns="_complete"), raw


def catalogue_union(tmdb, movies, links):
    """Keep valid unlinked MovieLens IDs and reconcile only direct external-ID links."""
    movies = movies.copy()
    acceptable = links[["movieId", "tmdbId", "imdbId"]].copy().drop_duplicates()
    acceptable = acceptable[~acceptable.duplicated("movieId", keep=False)]
    ml = movies.merge(acceptable, on="movieId", how="left", validate="one_to_one")
    imdb = tmdb.set_index("tmdb_id")["imdb_id"]
    observed = ml["tmdbId"].map(imdb).fillna("").str.extract(r"^tt0*([0-9]+)$")[0]
    linked = ml["imdbId"].fillna("").str.extract(r"^(?:tt)?0*([0-9]+)$")[0]
    conflicts = observed.notna() & linked.notna() & observed.ne(linked)
    ml.loc[conflicts, "tmdbId"] = pd.NA
    ml["key"] = np.where(ml["tmdbId"].notna(), "tmdb:" + ml["tmdbId"].astype(str),
                         "ml:" + ml["movieId"].astype(str))
    tmdb = tmdb.assign(key="tmdb:" + tmdb["tmdb_id"].astype(str), in_tmdb=True)
    ml = ml.sort_values("movieId")
    representative = ml.drop_duplicates("key").rename(columns={"title": "ml_title", "genres": "ml_genres"})
    catalogue = tmdb.merge(representative[["key", "ml_title", "ml_genres", "tmdbId"]], on="key",
                           how="outer", sort=False, validate="one_to_one")
    catalogue["in_tmdb"] = catalogue["in_tmdb"].eq(True)
    catalogue["in_movielens"] = catalogue["ml_title"].notna()
    catalogue["tmdb_id"] = catalogue["tmdb_id"].combine_first(catalogue.pop("tmdbId")).astype("Int64")
    catalogue["title"] = catalogue["title"].fillna("").replace("", pd.NA).combine_first(
        catalogue["original_title"].fillna("").replace("", pd.NA)).combine_first(catalogue["ml_title"])
    catalogue["title"] = catalogue["title"].fillna("Untitled (" + catalogue["key"] + ")")
    for name in ("original_title", "overview", "imdb_id", "ml_title"):
        catalogue[name] = catalogue[name].fillna("")
    catalogue["original_language"] = catalogue["original_language"].fillna("und")
    for name in LIST_FIELDS[:-1]:
        catalogue[name] = catalogue[name].map(lambda value: value if isinstance(value, list) else [])
    missing = catalogue["genres"].str.len().eq(0)
    catalogue.loc[missing, "genres"] = catalogue.loc[missing, "ml_genres"].map(tokens)
    catalogue = catalogue.drop(columns="ml_genres")
    catalogue["release_date"] = pd.to_datetime(catalogue["release_date"], format="%Y-%m-%d", errors="coerce")
    ml_year = catalogue["ml_title"].str.extract(r"\((\d{4})\)\s*$")[0]
    catalogue["year"] = catalogue["release_date"].dt.year.combine_first(
        pd.to_numeric(ml_year, errors="coerce")).astype("Int16")
    catalogue["is_indian"] = catalogue["countries"].map(
        lambda countries: any(value.casefold() in {"in", "india"} for value in countries))
    catalogue = catalogue.sort_values("key", ignore_index=True)
    catalogue["movie_id"] = np.arange(len(catalogue), dtype=np.int32)
    ml_map = ml[["movieId", "key"]].merge(catalogue[["key", "movie_id"]], on="key", validate="many_to_one")
    return catalogue, ml_map[["movieId", "movie_id"]], int(conflicts.sum())


def read_movielens(ml_root, config):
    movies = pd.read_csv(ml_root / "movies.csv", dtype=str, keep_default_na=False)
    links = pd.read_csv(ml_root / "links.csv", dtype=str, keep_default_na=False)
    for frame in (movies, links):
        frame["movieId"] = as_ids(frame["movieId"])
    links["tmdbId"] = as_ids(links["tmdbId"])
    raw = len(movies)
    if not config["smoke"] and (raw, len(links)) != (
        ML_RELEASE_COUNTS["movies.csv"], ML_RELEASE_COUNTS["links.csv"]
    ):
        raise ValueError("MovieLens movie/link counts do not match the stable 32M release.")
    movies = movies.dropna(subset=["movieId"]).drop_duplicates("movieId").copy()
    if config["smoke"]:
        movies = movies.head(config["smoke_ml_movies"])
    return movies, links.dropna(subset=["movieId"]), raw


def load_ratings(file, mapping, config):
    lookup = mapping.set_index("movieId")["movie_id"]
    limit = config["smoke_ratings_rows"] if config["smoke"] else None
    reader = pd.read_csv(file, usecols=["userId", "movieId", "rating", "timestamp"],
                         dtype=str, chunksize=config["csv_chunk_rows"], nrows=limit)
    parts = []
    seen = 0
    for chunk in tqdm(reader, desc="Rating chunks"):
        seen += len(chunk)
        uid = as_ids(chunk["userId"])
        item = as_ids(chunk["movieId"]).map(lookup)
        timestamp = pd.to_numeric(chunk["timestamp"], errors="coerce")
        rating = pd.to_numeric(chunk["rating"], errors="coerce")
        valid = (uid.notna() & item.notna() & timestamp.between(1, 2**32 - 1)
                 & (timestamp % 1 == 0) & rating.between(0.5, 5) & ((rating * 2) % 1 == 0))
        parts.append(pd.DataFrame(dict(user_id=uid[valid].to_numpy(dtype=np.int32),
                                       movie_id=item[valid].to_numpy(dtype=np.int32),
                                       rating=rating[valid].to_numpy(dtype=np.float32),
                                       timestamp=timestamp[valid].to_numpy(dtype=np.uint32))))
    if not config["smoke"] and seen != ML_RELEASE_COUNTS["ratings.csv"]:
        raise ValueError(f"Expected {ML_RELEASE_COUNTS['ratings.csv']:,} MovieLens ratings, read {seen:,}.")
    if not parts:
        raise ValueError("No ratings were read.")
    frame = pd.concat(parts, ignore_index=True)
    parts.clear()
    frame = frame.sort_values("timestamp", kind="stable", ignore_index=True)
    frame = frame.drop_duplicates(["user_id", "movie_id"], keep="first", ignore_index=True)
    return frame, seen


def split_boundaries(ratings, fractions):
    if len(fractions) != 4 or sorted(set(fractions)) != list(fractions) or not 0 < fractions[0] < fractions[-1] < 1:
        raise ValueError("Supply four strictly increasing split fractions in (0, 1).")
    times = ratings["timestamp"].to_numpy()
    if len(times) < len(SPLITS) or (times[1:] < times[:-1]).any():
        raise ValueError("Insufficient ratings or unsorted timestamps for temporal splitting.")
    cuts = times[(len(times) * np.asarray(fractions)).astype(int)]
    indexes = np.r_[0, np.searchsorted(times, cuts, side="left"), len(times)]
    if np.any(np.diff(indexes) <= 0):
        raise ValueError("An event window is empty after preserving timestamp ties. Adjust split fractions.")
    return [int(value) for value in cuts], indexes


def past_tags(file, mapping, cutoff, config):
    if not file.is_file():
        return {}
    lookup = mapping.set_index("movieId")["movie_id"]
    result = {}
    for chunk in tqdm(pd.read_csv(file, dtype=str, chunksize=config["csv_chunk_rows"]), desc="Tag chunks"):
        if not {"movieId", "tag", "timestamp"} <= set(chunk):
            raise ValueError("Invalid optional MovieLens tag file.")
        time = pd.to_numeric(chunk["timestamp"], errors="coerce")
        mask = time.gt(0) & time.lt(cutoff) & chunk["tag"].notna()
        subset = chunk.loc[mask, ["movieId", "tag"]]
        movies = as_ids(subset["movieId"]).map(lookup)
        for movie, value in zip(movies, subset["tag"]):
            if pd.notna(movie) and value.strip():
                tags = result.setdefault(int(movie), {})
                if len(tags) < config["max_tags"]:
                    tags[value.strip()[:100]] = None
    return result


def validate_catalogue(catalogue):
    if catalogue.empty or not np.array_equal(catalogue["movie_id"].to_numpy(), np.arange(len(catalogue))):
        raise ValueError("Catalogue IDs must be contiguous and in row order.")
    if catalogue["key"].duplicated().any() or not (catalogue["in_tmdb"] | catalogue["in_movielens"]).all():
        raise ValueError("Invalid catalogue provenance.")


def preprocess(config, work, path, state):
    with TemporaryDirectory(prefix=".cinematch-source-", dir=work) as cache:
        return _preprocess(config, Path(cache), path, state)


def _preprocess(config, work, path, state):
    tmdb_file, ml_root, datasets = discover(config, work)
    datasets["tmdb"]["sha256"] = sha256(tmdb_file)
    datasets["movielens"]["files_sha256"] = {
        name: sha256(ml_root / name) for name in ("movies.csv", "links.csv", "ratings.csv", "tags.csv")
        if (ml_root / name).is_file()
    }
    state["datasets"] = datasets
    tmdb, tmdb_raw = load_tmdb(tmdb_file, config)
    movies, links, ml_raw = read_movielens(ml_root, config)
    catalogue, mapping, conflicts = catalogue_union(tmdb, movies, links)
    del tmdb, movies, links
    validate_catalogue(catalogue)
    ratings, raw = load_ratings(ml_root / "ratings.csv", mapping, config)
    cuts, indexes = split_boundaries(ratings, config["split_fractions"])
    counts = np.bincount(ratings["movie_id"], minlength=len(catalogue))
    train_counts = np.bincount(ratings["movie_id"].iloc[:indexes[1]], minlength=len(catalogue))
    catalogue["has_ratings"] = counts > 0
    catalogue["has_base_cf"] = train_counts > 0
    catalogue["has_overview"] = catalogue["overview"].ne("")
    catalogue["metadata_fields"] = sum(catalogue[col].str.len().gt(0).astype("int8")
                                       for col in ("overview", *LIST_FIELDS[:-1]))
    tags = past_tags(ml_root / "tags.csv", mapping, cuts[0], config)
    catalogue["tags"] = [list(tags.get(movie, {})) for movie in range(len(catalogue))]
    windows = {}
    for name, left, right in tqdm(zip(SPLITS, indexes, indexes[1:]), total=len(SPLITS), desc="Write windows"):
        frame = ratings.iloc[left:right]
        frame.to_parquet(path / f"{name}.parquet", index=False)
        windows[name] = {"rows": len(frame), "first": int(frame["timestamp"].iloc[0]),
                         "last": int(frame["timestamp"].iloc[-1])}
    report = {
        "tmdb_rows_read": tmdb_raw, "movielens_movies_file_rows": ml_raw,
        "tmdb_movies": int(catalogue["in_tmdb"].sum()), "movielens_ids_retained": len(mapping),
        "union_movies": len(catalogue), "overlap": int((catalogue.in_tmdb & catalogue.in_movielens).sum()),
        "tmdb_only": int((catalogue.in_tmdb & ~catalogue.in_movielens).sum()),
        "movielens_only": int((~catalogue.in_tmdb & catalogue.in_movielens).sum()),
        "imdb_conflicts_unlinked": conflicts,
        "ratings_rows_read": raw, "retained_ratings": len(ratings), "users": ratings.user_id.nunique(),
        "no_ratings": int((counts == 0).sum()), "base_cf_movies": int((train_counts > 0).sum()),
        "languages": catalogue["original_language"].value_counts().to_dict(),
        "production_country_india": int(catalogue["is_indian"].sum()),
        "indian_language_counts": {
            lang: int(count) for lang, count in
            catalogue["original_language"].value_counts().reindex(sorted(INDIAN_LANGS), fill_value=0).items()},
        "missing_pct": {col: round(100 * float(catalogue[col].str.len().eq(0).mean()), 3)
                        for col in ("original_title", "overview", *LIST_FIELDS)},
        "missing_language_pct": round(100 * float(catalogue.original_language.eq("und").mean()), 3),
        "missing_release_year_pct": round(100 * float(catalogue.year.isna().mean()), 3),
        "windows": windows, "cutoffs_unix": cuts, "smoke": config["smoke"],
        "datasets": datasets,
    }
    catalogue.to_parquet(path / "catalogue.parquet", index=False)
    mapping.to_parquet(path / "movielens_id_map.parquet", index=False)
    catalogue.loc[catalogue.tmdb_id.notna(), ["tmdb_id", "movie_id", "in_tmdb"]].to_parquet(
        path / "tmdb_id_map.parquet", index=False)
    write_json(path / "preprocessing_report.json", report)
    state["identity"] = identity_for(path, config["smoke"])
    state["metrics"] = report
    return report
