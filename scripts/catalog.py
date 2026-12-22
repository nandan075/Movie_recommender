"""Stream a verified Notebook 01 snapshot into a migrated CineMatch database."""

import argparse
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from time import perf_counter

import psycopg
import pyarrow.parquet as pq
from psycopg.types.json import Jsonb

FILES = (
    "catalogue.parquet",
    "movielens_id_map.parquet",
    "tmdb_id_map.parquet",
    "preprocessing_report.json",
)


def verified(root):
    info = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    if (info["stage"], info["schema"], info["status"]) != (
        "01_preprocessing",
        1,
        "complete",
    ):
        raise ValueError("Expected completed Notebook 01")
    files = {f["filename"]: f for f in info["artifacts"]}
    for name in FILES:
        p = root / name
        with p.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if p.stat().st_size != files[name]["bytes"] or digest != files[name]["sha256"]:
            raise ValueError(f"Invalid source file {name}")
    identity = info["identity"]
    if not identity["smoke"]:
        with (root / "manifest.json").open("rb") as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != "79391b3d15afbb03848df4cbd152773f4c3c8a2a4ca6aba56dcca0f1018e1030"
            ):
                raise ValueError("Notebook 01 is not paired with the approved 08 release")
    if (
        identity["catalogue"] != files[FILES[0]]["sha256"]
        or identity["preprocessing"] != files[FILES[3]]["sha256"]
    ):
        raise ValueError("Preprocessing identity mismatch")
    return identity


def positive(n):
    if type(n) is not int or n < 1:
        raise ValueError("Invalid external ID")
    return str(n)


def mappings(root, n):
    ml = defaultdict(list)
    seen = set()
    for batch in pq.ParquetFile(root / FILES[1]).iter_batches():
        for row in batch.to_pylist():
            value = positive(row["movieId"])
            i = row["movie_id"]
            if value in seen or type(i) is not int or not 0 <= i < n:
                raise ValueError(f"Duplicate or conflicting MovieLens ID {value}")
            seen.add(value)
            ml[i].append(value)
    # Canonical row offsets are dense. Keep TMDB values in an integer array.
    from array import array

    tmdb = array("q", [0]) * n
    for batch in pq.ParquetFile(root / FILES[2]).iter_batches():
        for row in batch.to_pylist():
            i = row["movie_id"]
            if type(i) is not int or not 0 <= i < n or tmdb[i]:
                raise ValueError(f"Conflicting TMDB mapping for {i}")
            positive(row["tmdb_id"])
            tmdb[i] = row["tmdb_id"]
    return ml, tmdb


def clean(value):
    if value is None:
        return None
    if not isinstance(value, str) or "\0" in value:
        raise ValueError("Invalid text")
    return value.strip() or None


def normalize(row, ml, tmdb):
    i = row["movie_id"]
    if type(i) is not int or not 0 <= i < len(tmdb):
        raise ValueError("Invalid canonical ID")
    title = clean(row["title"])
    if not title:
        raise ValueError("Missing title")
    external = []
    key = row["key"]
    if tmdb[i] != (row["tmdb_id"] or 0) or bool(ml.get(i)) != row["in_movielens"]:
        raise ValueError("Mapping disagrees with catalogue")
    if tmdb[i]:
        external.append(["TMDB", str(tmdb[i])])
        if key != f"tmdb:{tmdb[i]}":
            raise ValueError("TMDB key conflict")
    elif key not in ["ml:" + v for v in ml.get(i, [])]:
        raise ValueError("MovieLens key conflict")
    external.extend(["MOVIELENS", v] for v in ml.get(i, []))
    imdb = clean(row["imdb_id"])
    if imdb:
        if not re.fullmatch("tt[0-9]+", imdb):
            raise ValueError("Malformed IMDb ID")
        external.append(["IMDB", imdb])
    language = clean(row["original_language"])
    language = language.lower() if language else None
    if language == "und":
        language = None
    year = row["year"]
    release = row["release_date"]
    if release is not None and not isinstance(release, date):
        raise ValueError("Invalid date")
    if year is not None and (type(year) is not int or not 1 <= year <= 9999):
        raise ValueError("Invalid release year")
    if not isinstance(row["genres"], list):
        raise ValueError("Invalid genres")
    genres = sorted({g.lower() for val in row["genres"] if (g := clean(val))})
    return dict(
        canonical=i,
        key=key,
        title=title,
        original=clean(row["original_title"]),
        overview=clean(row["overview"]),
        released=release.isoformat()[:10] if release else None,
        year=year,
        language=language,
        indian=row["is_indian"],
        cf=row["has_base_cf"],
        tmdb=row["in_tmdb"],
        ml=row["in_movielens"],
        external=external,
        genres=genres,
    )


STAGE = """CREATE TEMP TABLE incoming ON COMMIT DROP AS
SELECT * FROM jsonb_to_recordset(%s) AS v(canonical int,key text,title text,original text,overview text,
released date,year smallint,language text,indian bool,cf bool,tmdb bool,ml bool,external jsonb,genres jsonb)"""
UPSERT = """INSERT INTO "Movie" AS m ("canonicalId","sourceKey",title,"originalTitle",overview,"releaseDate",year,language,
"isIndian","hasBaseCf","inTmdb","inMovielens")
SELECT canonical,key,title,original,overview,released,year,language,indian,cf,tmdb,ml FROM incoming
ON CONFLICT ("canonicalId") DO UPDATE SET
(title,"originalTitle",overview,"releaseDate",year,language,"isIndian","hasBaseCf","inTmdb","inMovielens","updatedAt")=
(excluded.title,excluded."originalTitle",excluded.overview,excluded."releaseDate",excluded.year,excluded.language,excluded."isIndian",excluded."hasBaseCf",excluded."inTmdb",excluded."inMovielens",now())
WHERE (m.title,m."originalTitle",m.overview,m."releaseDate",m.year,m.language,m."isIndian",m."hasBaseCf",m."inTmdb",m."inMovielens")
IS DISTINCT FROM (excluded.title,excluded."originalTitle",excluded.overview,excluded."releaseDate",excluded.year,excluded.language,excluded."isIndian",excluded."hasBaseCf",excluded."inTmdb",excluded."inMovielens")"""


def write_batch(db, rows, report):
    if not rows:
        return
    try:
        with db.transaction():
            db.execute(STAGE, (Jsonb(rows),))
            present, conflict = db.execute(
                'SELECT count(*),bool_or(m."sourceKey"<>i.key) FROM incoming i JOIN "Movie" m ON m."canonicalId"=i.canonical'
            ).fetchone()
            if conflict:
                raise ValueError("Canonical ID reassignment")
            changed = db.execute(UPSERT).rowcount
            db.execute("""INSERT INTO "ExternalMovieId" ("movieId",source,value)
                SELECT m.id,(v->>0)::"Source",v->>1 FROM incoming i
                JOIN "Movie" m ON m."canonicalId"=i.canonical CROSS JOIN LATERAL jsonb_array_elements(i.external) v
                ON CONFLICT (source,value) DO NOTHING""")
            mismatch = db.execute("""SELECT v->>0,v->>1 FROM incoming i JOIN "Movie" m ON m."canonicalId"=i.canonical
              CROSS JOIN LATERAL jsonb_array_elements(i.external) v
              JOIN "ExternalMovieId" e ON e.source=(v->>0)::"Source" AND e.value=v->>1
              WHERE m.id<>e."movieId" LIMIT 1""").fetchone()
            if mismatch:
                raise ValueError(f"Conflicting external ID {mismatch}")
            db.execute("""INSERT INTO "Genre"(name) SELECT DISTINCT jsonb_array_elements_text(genres) FROM incoming
                         ON CONFLICT DO NOTHING""")
            db.execute("""INSERT INTO "MovieGenre" ("movieId","genreId") SELECT m.id,g.id
                 FROM incoming i JOIN "Movie" m ON m."canonicalId"=i.canonical
                 CROSS JOIN LATERAL jsonb_array_elements_text(i.genres) v
                 JOIN "Genre" g ON g.name=v ON CONFLICT DO NOTHING""")
        report["inserted"] += len(rows) - present
        report["updated"] += changed - (len(rows) - present)
        report["unchanged"] += len(rows) - changed
    except (psycopg.IntegrityError, psycopg.DataError, ValueError) as exc:
        if len(rows) > 1:
            mid = len(rows) // 2
            write_batch(db, rows[:mid], report)
            write_batch(db, rows[mid:], report)
        else:
            report["rejected"].append(
                {"id": rows[0]["canonical"], "error": str(exc).splitlines()[0]}
            )


def resolve(db, ids):
    if any(type(i) is not int or not 0 <= i <= 2147483647 for i in ids):
        raise ValueError("Invalid ID")
    found = dict(
        db.execute(
            'SELECT "canonicalId",title FROM "Movie" WHERE available AND "canonicalId"=ANY(%s)',
            (ids,),
        )
    )
    return {"resolved": found, "unresolved": [i for i in ids if i not in found]}


def import_catalog(db, root, batch_size=2000):
    if not db.execute("SELECT pg_try_advisory_lock(801083)").fetchone()[0]:
        raise ValueError("Catalogue import already running")
    try:
        return _import_catalog(db, root, batch_size)
    finally:
        db.execute("SELECT pg_advisory_unlock(801083)")


def _import_catalog(db, root, batch_size):
    if not 1 <= batch_size <= 10000:
        raise ValueError("Invalid batch size")
    start = perf_counter()
    identity = verified(root)
    src = pq.ParquetFile(root / FILES[0])
    n = src.metadata.num_rows
    if not identity["smoke"] and n != 1538596:
        raise ValueError("Expected the full Notebook 08 catalogue")
    if n != json.loads((root / FILES[3]).read_text(encoding="utf8"))["union_movies"]:
        raise ValueError("Row count mismatch")
    ml, tmdb = mappings(root, n)
    with db.transaction():
        pair = (identity["catalogue"], identity["preprocessing"])
        db.execute(
            'INSERT INTO "CatalogSnapshot" (id,"catalogueSha256","preprocessingSha256") VALUES (1,%s,%s) ON CONFLICT DO NOTHING',
            pair,
        )
        if (
            db.execute(
                'SELECT "catalogueSha256","preprocessingSha256" FROM "CatalogSnapshot"'
            ).fetchone()
            != pair
        ):
            raise ValueError("Different catalogue snapshot. Use an independent database.")
        db.execute('UPDATE "CatalogSnapshot" SET "verifiedRows"=0 WHERE id=1')
    report = dict(
        identity=identity,
        source=n,
        inserted=0,
        updated=0,
        unchanged=0,
        duplicates=0,
        rejected=[],
        optional_imdb_omitted=0,
        missing=Counter(),
    )
    seen = bytearray(n)
    processed = 0
    # IMDb is optional. Ambiguous IDs must never shadow a canonical TMDB/ML row.
    imdb_counts = Counter()
    for batch in src.iter_batches(columns=["imdb_id"]):
        imdb_counts.update(x for x in batch.column(0).to_pylist() if x)
    columns = [
        "movie_id",
        "title",
        "key",
        "tmdb_id",
        "in_movielens",
        "imdb_id",
        "original_language",
        "year",
        "release_date",
        "genres",
        "original_title",
        "overview",
        "is_indian",
        "has_base_cf",
        "in_tmdb",
    ]
    for batch in src.iter_batches(batch_size=batch_size, columns=columns):
        rows = []
        for row in batch.to_pylist():
            try:
                imdb = row["imdb_id"]
                if imdb and (imdb_counts[imdb] != 1 or not re.fullmatch("tt[0-9]+", imdb)):
                    row["imdb_id"] = None
                    report["optional_imdb_omitted"] += 1
                item = normalize(row, ml, tmdb)
                i = item["canonical"]
                if seen[i]:
                    report["duplicates"] += 1
                    continue
                seen[i] = 1
                rows.append(item)
                report["missing"].update(k for k, v in item.items() if v is None or v == [])
            except (ValueError, TypeError) as exc:
                report["rejected"].append(dict(id=row.get("movie_id"), error=str(exc)))
        write_batch(db, rows, report)
        processed += len(batch)
        print(
            json.dumps(
                {
                    "processed": processed,
                    "source": n,
                    "rejected": len(report["rejected"]),
                }
            ),
            flush=True,
        )
    counts = db.execute(
        """SELECT count(*),count(language),count(*) FILTER (WHERE "isIndian"),
         count(*) FILTER (WHERE NOT "hasBaseCf"),count(*) FILTER (WHERE "canonicalId" BETWEEN 0 AND %s),
         count(*) FILTER (WHERE "inTmdb" AND NOT "inMovielens") FROM "Movie" """,
        (n - 1,),
    ).fetchone()
    report.update(
        zip(
            [
                "movies",
                "languages",
                "indian",
                "without_cf",
                "canonical_matches",
                "tmdb_only",
            ],
            counts,
            strict=True,
        )
    )
    report["external_ids"] = dict(
        db.execute('SELECT source,count(*) FROM "ExternalMovieId" GROUP BY source')
    )
    report["genres"], report["genre_links"] = db.execute(
        'SELECT count(DISTINCT "movieId"),count(*) FROM "MovieGenre"'
    ).fetchone()
    report["valid"] = report["inserted"] + report["updated"] + report["unchanged"]
    report["missing_canonical"] = [
        r[0]
        for r in db.execute(
            'SELECT i FROM generate_series(0,%s) i LEFT JOIN "Movie" m ON m."canonicalId"=i WHERE m.id IS NULL',
            (n - 1,),
        )
    ]
    report["seconds"] = round(perf_counter() - start, 4)
    report["complete"] = report["valid"] == report["movies"] == report["canonical_matches"] == n
    if report["complete"]:
        db.execute('UPDATE "CatalogSnapshot" SET "verifiedRows"=%s WHERE id=1', (n,))
        db.execute('ANALYZE "Movie"')
    report["database_bytes"] = db.execute("SELECT pg_database_size(current_database())").fetchone()[
        0
    ]
    return report


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--report", type=Path, default=Path("reports/local/import.json"))
    parser.add_argument("--batch-size", type=int, default=2000)
    parser.add_argument("--resolve", nargs="+", type=int)
    parser.add_argument("--fixture", action="store_true", help="Only for a dedicated test database")
    opts = parser.parse_args()
    opts.report.parent.mkdir(parents=True, exist_ok=True)
    try:
        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
            if not opts.resolve:
                smoke = verified(opts.source)["smoke"]
                if smoke != opts.fixture or (smoke and not db.info.dbname.endswith("_test")):
                    raise ValueError(
                        "Smoke imports require --fixture and a dedicated _test database"
                    )
            report = (
                resolve(db, opts.resolve)
                if opts.resolve
                else import_catalog(db, opts.source, opts.batch_size)
            )
    except (ValueError, OSError, KeyError) as exc:
        opts.report.write_text(json.dumps(dict(complete=False, error=str(exc))), encoding="utf8")
        raise
    opts.report.write_text(json.dumps(report, indent=2), encoding="utf8")
    print(json.dumps(report))
    if not report.get("complete", True):
        raise SystemExit(1)
