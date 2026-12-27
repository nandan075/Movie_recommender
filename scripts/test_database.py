"""Run only on an isolated migrated database with the Notebook 01 smoke catalogue."""

import os
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import catalog
import psycopg
import pytest


@pytest.fixture()
def db():
    url = os.environ["TEST_DATABASE_URL"]
    if not urlparse(url).path.endswith("_test"):
        raise ValueError("Require isolated _test database")
    with psycopg.connect(url, autocommit=True) as conn:
        yield conn


@pytest.fixture()
def source():
    path = Path(os.environ["TEST_CATALOG"])
    assert catalog.verified(path)["smoke"]
    return path


def test_repeat(db, source):
    first = catalog.import_catalog(db, source, 9)
    again = catalog.import_catalog(db, source, 9)
    assert first["complete"] and again["valid"] == again["unchanged"] == 36
    assert again["external_ids"] == {"MOVIELENS": 30, "TMDB": 25, "IMDB": 25}
    assert again["genre_links"] == 36 and again["indian"] == 21
    assert again["without_cf"] == 8 and again["tmdb_only"] == 6
    assert again["missing_canonical"] == []
    assert again["database_bytes"] > 0
    assert db.execute('SELECT "verifiedRows" FROM "CatalogSnapshot" WHERE id=1').fetchone() == (36,)


def test_interrupted_import_disables_ranking(db, source, monkeypatch):
    def interrupted(*args, **kwargs):
        raise RuntimeError("interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(catalog, "write_batch", interrupted)
        with pytest.raises(RuntimeError, match="interrupted"):
            catalog.import_catalog(db, source, 9)
    assert db.execute('SELECT "verifiedRows" FROM "CatalogSnapshot" WHERE id=1').fetchone() == (0,)
    assert catalog.import_catalog(db, source, 9)["complete"]


def test_resolve(db):
    with db.transaction(force_rollback=True):
        db.execute('UPDATE "Movie" SET available=false WHERE "canonicalId"=1')
        res = catalog.resolve(db, [0, 1, 2, 2147483647])
        assert list(sorted(res["resolved"])) == [0, 2]
        assert res["unresolved"] == [1, 2147483647]


@pytest.mark.parametrize(
    "query",
    [
        'UPDATE "Movie" SET "canonicalId"=0 WHERE "canonicalId"=1',
        'INSERT INTO "ExternalMovieId" SELECT * FROM "ExternalMovieId" LIMIT 1',
        'INSERT INTO "MovieGenre" SELECT * FROM "MovieGenre" LIMIT 1',
        'INSERT INTO "MovieGenre" VALUES (-1,-1)',
        'INSERT INTO "Rating" SELECT * FROM "Rating" LIMIT 1',
        'INSERT INTO "WatchlistItem" SELECT * FROM "WatchlistItem" LIMIT 1',
        'UPDATE "Rating" SET value=4.2',
        "UPDATE \"User\" SET email='NOTNORMALIZED'",
    ],
)
def test_constraints(db, query):
    uid = uuid4()
    with pytest.raises(psycopg.IntegrityError):
        with db.transaction(force_rollback=True):
            db.execute(
                'INSERT INTO "User"(id,email,"displayName","passwordHash","updatedAt") VALUES (%s,%s,%s,%s,now())',
                (uid, str(uid) + "@example.invalid", "Fixture", "disabled"),
            )
            mid = db.execute('SELECT id FROM "Movie" LIMIT 1').fetchone()[0]
            db.execute(
                'INSERT INTO "Rating"("userId","movieId",value,"updatedAt") VALUES (%s,%s,4.5,now())',
                (uid, mid),
            )
            db.execute(
                'INSERT INTO "WatchlistItem"("userId","movieId") VALUES (%s,%s)',
                (uid, mid),
            )
            db.execute(query)
    assert not db.execute('SELECT 1 FROM "User" WHERE id=%s', (uid,)).fetchone()


def test_source_namespace(db):
    with db.transaction(force_rollback=True):
        db.execute(
            """INSERT INTO "ExternalMovieId"(source,value,"movieId") SELECT 'TMDB','1',id FROM "Movie" WHERE "canonicalId"=0"""
        )
        assert db.execute(
            """SELECT count(DISTINCT "movieId") FROM "ExternalMovieId" WHERE value='1'"""
        ).fetchone() == (2,)


def test_bad_input_and_external_conflict(db, source):
    ml, tmdb = catalog.mappings(source, 36)
    row = next(catalog.pq.ParquetFile(source / "catalogue.parquet").iter_batches()).to_pylist()[0]
    with pytest.raises(ValueError):
        catalog.normalize(dict(row, title=""), ml, tmdb)
    entry = catalog.normalize(row, ml, tmdb)
    entry["title"] = "Must roll back"
    entry["external"].append(["MOVIELENS", "1"])
    report = {"rejected": []}
    catalog.write_batch(db, [entry], report)
    assert "Conflicting external" in report["rejected"][0]["error"]
    assert catalog.resolve(db, [0])["resolved"][0] == row["title"]


def test_model_output_ids(db, source):
    import json

    import pyarrow.parquet as pq

    output = source.parent / "08_final_models"
    assert json.loads((output / "manifest.json").read_text())["identity"] == catalog.verified(
        source
    )
    for mode in ("movie", "personal"):
        rows = pq.read_table(output / f"{mode}_test.parquet", columns=["recommended"]).to_pylist()
        ids = sorted({movie for row in rows for movie in row["recommended"]})
        assert ids and not catalog.resolve(db, ids)["unresolved"]
