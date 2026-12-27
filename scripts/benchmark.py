"""Black-box checks with a live database. Default mode requires the full release."""

import argparse
import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from dotenv import load_dotenv


def percentiles(values):
    rows = sorted(values)
    return {f"p{q}_ms": round(rows[math.ceil(q * len(rows) / 100) - 1], 4) for q in (50, 95, 99)}


def elapsed(start):
    return (time.perf_counter() - start) * 1000


def measure(fn, count, workers=1):
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        samples = list(pool.map(fn, range(count)))
    duration = elapsed(start)
    return dict(
        samples=count,
        workers=workers,
        throughput_rps=round(count * 1000 / duration, 2),
        **{k: percentiles([r[k] for r in samples]) for k in samples[0]},
    )


def require(ok, message):
    if not ok:
        raise ValueError(message)


def run(options, db, client):
    app = os.getenv("VITE_API_BASE_URL", "http://localhost:3000/api/v1").rstrip("/")
    ml = os.getenv("ML_SERVICE_URL", "http://localhost:8000").rstrip("/")

    def call(path, payload=None, status=200):
        rid = uuid4().hex
        start = time.perf_counter()
        r = client.request(
            "GET" if payload is None else "POST", path, json=payload, headers={"X-Request-ID": rid}
        )
        total = elapsed(start)
        require(
            r.status_code == status and r.headers.get("x-request-id") == rid,
            f"Unexpected response {r.status_code} at {path}",
        )
        timing = {
            k: float(x)
            for k, x in re.findall(r"([a-z]+);dur=([0-9.]+)", r.headers.get("server-timing", ""))
        }
        if "ml" in timing and "inference" in timing:
            timing["ml_roundtrip_minus_inference"] = timing["ml"] - timing["inference"]
        return r.json(), dict(http=total, **timing)

    meta = call(ml + "/model/info")[0]
    snap = db.execute(
        'SELECT "verifiedRows","catalogueSha256","preprocessingSha256" FROM "CatalogSnapshot" WHERE id=1'
    ).fetchone()
    count = db.execute('SELECT count(*) FROM "Movie"').fetchone()[0]
    if options.fixture:
        require(
            db.info.dbname.endswith("_test") and count == 36 and not meta["ready"],
            "Expected isolated 36-row fixture with inference disabled",
        )
    else:
        require(
            meta["ready"]
            and meta["version"] == "cinematch-08-ecc3331475380f9d"
            and count == 1538596,
            "Real release unavailable",
        )
        require(
            snap == (count, meta["catalogue_sha256"], meta["preprocessing_sha256"]),
            "Snapshot mismatch",
        )
    call(ml + "/health/ready", status=503 if options.fixture else 200)
    call(app + "/health/ready")
    sample = db.execute(
        'SELECT "canonicalId",title FROM "Movie" WHERE available ORDER BY "hasBaseCf" DESC,"canonicalId" LIMIT 12'
    ).fetchall()
    seed, title = sample[0]
    require(call(f"{app}/movies/{seed}")[0]["title"] == title, "Wrong title")
    require(
        call(app + "/movies?q=" + str(httpx.QueryParams({"q": title[:30]}))[2:])[0]["items"],
        "Search failed",
    )
    call(app + "/recommendations/similar", {"canonicalId": -1}, 400)
    call(app + "/recommendations/personal", {}, 400)
    call(app + "/recommendations/similar", {"canonicalId": count}, 404)
    n = options.requests

    def lookup(i):
        start = time.perf_counter()
        db.execute(
            'SELECT title FROM "Movie" WHERE "canonicalId"=%s AND available',
            (sample[i % len(sample)][0],),
        ).fetchone()
        return dict(query=elapsed(start))

    report = dict(
        fixture=options.fixture,
        rows=count,
        db_bytes=db.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        database=measure(lookup, n),
        details=measure(lambda i: call(f"{app}/movies/{sample[i % len(sample)][0]}")[1], n),
    )
    for mode in ("similar", "personal"):
        path = "/recommendations/" + mode

        def request(i, mode=mode, path=path, direct=False):
            ids = [sample[(i + j) % len(sample)][0] for j in range(3)]
            key = "movie_id" if direct else "canonicalId"
            body = (
                {key: ids[0]}
                if mode == "similar"
                else {
                    "history": [
                        {key: a, "rating": 5, "timestamp": 1700000000 + j}
                        for j, a in enumerate(ids)
                    ]
                }
            )
            return call(
                (ml if direct else app) + path,
                {**body, "limit": 6},
                503 if options.fixture else 200,
            )

        detail, first = request(0)
        raw, direct_time = request(0, direct=True)
        if options.fixture:
            require("unavailable" in detail["message"].lower(), "Expected unavailable service")
            report[mode] = dict(first_unavailable_ms=first, fastapi_unavailable_ms=direct_time)
            continue
        items = detail["items"]
        require(items and len(items) == len(raw["items"]), "Missing ranked items")
        titles = dict(
            db.execute(
                'SELECT "canonicalId",title FROM "Movie" WHERE "canonicalId"=ANY(%s)',
                ([r["canonicalId"] for r in items],),
            )
        )
        for item, pred in zip(items, raw["items"], strict=True):
            require(
                item["canonicalId"] == pred["movie_id"]
                and item["rank"] == pred["rank"]
                and item["title"] == titles[item["canonicalId"]]
                and math.isclose(item["score"], pred["score"], abs_tol=1e-6, rel_tol=1e-5),
                "Enrichment mismatch",
            )
        require("inference" in first and "enrich" in first, "Missing service timing")
        report[mode] = dict(
            first_api_ms=first,
            fastapi=measure(lambda i, fn=request: fn(i, direct=True)[1], n),
            serial=measure(lambda i, fn=request: fn(i)[1], n),
            concurrent=measure(lambda i, fn=request: fn(i)[1], n, 2),
        )
    report["model"] = call(ml + "/model/info")[0]
    return report


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--requests", type=int, choices=range(10, 501), default=100, metavar="10..500"
    )
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--report", type=Path, default=Path("reports/local/benchmark.json"))
    args = parser.parse_args()
    with (
        psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as connection,
        httpx.Client(timeout=15, trust_env=False) as client,
    ):
        result = run(args, connection, client)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result, indent=2))
