"""Run both generations of SQL in a transaction on an isolated test schema."""

import os
from pathlib import Path
from urllib.parse import urlparse
from uuid import uuid4

import psycopg
from psycopg import sql


def test_phase_one_watchlist_upgrade():
    url = os.environ["TEST_DATABASE_URL"]
    assert urlparse(url).path.endswith("_test")
    schema = sql.Identifier("upgrade_" + uuid4().hex)
    root = Path(__file__).resolve().parents[1] / "backend/prisma/migrations"
    migrations = sorted(root.glob("*/migration.sql"))
    with psycopg.connect(url) as db, db.transaction(force_rollback=True):
        db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        db.execute(sql.SQL("SET LOCAL search_path TO {}, public").format(schema))
        for path in migrations[:2]:
            db.execute(path.read_text(encoding="utf8"))
        owner = uuid4()
        db.execute(
            """INSERT INTO "User"(id,email,"displayName","passwordHash","updatedAt")
            VALUES (%s,'owner@example.invalid','Owner','disabled',now())""",
            (owner,),
        )
        db.execute(
            """INSERT INTO "Movie"("canonicalId","sourceKey",title,"isIndian","hasBaseCf",
            "inTmdb","inMovielens") VALUES (0,'fixture','Original',false,false,true,false)"""
        )
        db.execute('INSERT INTO "WatchlistItem" ("userId","movieId") VALUES (%s,1)', (owner,))
        migration = migrations[2].read_text(encoding="utf8").strip()
        assert migration.startswith("BEGIN;") and migration.endswith("COMMIT;")
        db.execute(migration[6:-7])
        assert db.execute(
            """SELECT w."userId",w."isPublic",m."canonicalId" FROM "WatchlistItem" i
            JOIN "Watchlist" w ON i."listId"=w.id JOIN "Movie" m ON m.id=i."movieId" """
        ).fetchall() == [(owner, False, 0)]
