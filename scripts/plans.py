"""Capture actual PostgreSQL plans. Only use a disposable fixture database."""

import os
from urllib.parse import urlparse

import psycopg

url = os.environ["TEST_DATABASE_URL"]
if not urlparse(url).path.endswith("_test"):
    raise ValueError("Require isolated test database")
with psycopg.connect(url) as db:
    print("# PostgreSQL fixture plans\n")
    print(
        "Captured with",
        db.execute("show server_version").fetchone()[0],
        "and",
        db.execute('SELECT count(*) FROM "Movie"').fetchone()[0],
        "movies. Tiny tables cannot predict production performance.\n",
    )
    for table in ("Movie", "ExternalMovieId"):
        db.execute(f'ANALYZE "{table}"')
    for sql in [
        'SELECT title FROM "Movie" WHERE "canonicalId"=0 AND available',
        """SELECT "movieId" FROM "ExternalMovieId" WHERE source='MOVIELENS' AND value='1'""",
        'SELECT "canonicalId",title FROM "Movie" WHERE available ORDER BY "canonicalId" LIMIT 6',
    ]:
        print(f"~~~sql\nEXPLAIN (ANALYZE, BUFFERS) {sql}\n~~~\n~~~")
        for r in db.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql):
            print(r[0])
        print("~~~\n")
