"""Compare fixed real API requests at controlled concurrency from the same host."""

import argparse
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
from benchmark import elapsed, percentiles, require
from dotenv import load_dotenv

VERSION = "cinematch-08-ecc3331475380f9d"


def check_result(result, prediction, titles):
    require(result["version"] == prediction["version"] == VERSION, "Version mismatch")
    require(len(result["items"]) == len(prediction["items"]) > 0, "Incomplete response")
    for rank, (row, ref) in enumerate(zip(result["items"], prediction["items"], strict=True), 1):
        require(
            row["canonicalId"] == ref["movie_id"]
            and row["title"] == titles[ref["movie_id"]]
            and row["rank"] == ref["rank"] == rank
            and row["strategy"] == ref["strategy"]
            and math.isfinite(row["score"])
            and math.isclose(row["score"], ref["score"], rel_tol=1e-5, abs_tol=1e-6),
            "Prediction or metadata mismatch",
        )


def prepare(client, db, ml, api):
    ids = [0, 123, 9999, 300000, 800000, 1538595]
    for has in (True, False):
        ids.extend(
            x[0]
            for x in db.execute(
                'SELECT "canonicalId" FROM "Movie" WHERE "hasBaseCf"=%s AND "canonicalId">60000 ORDER BY "canonicalId" LIMIT 3',
                (has,),
            )
        )
    require(len(set(ids)) == 12, "Seed selection changed")
    items = {}
    for mode in ("similar", "personal"):
        path = "/recommendations/" + mode
        cases = []
        for i, seed in enumerate(ids):
            if mode == "similar":
                payload = {"canonicalId": seed, "limit": 10}
                direct = {"movie_id": seed, "limit": 10}
            else:
                history = [
                    {
                        "canonicalId": ids[(i + j) % len(ids)],
                        "rating": 5,
                        "timestamp": 1700000000 + j,
                    }
                    for j in range(3)
                ]
                payload = {"history": history, "limit": 10}
                direct = {
                    "history": [
                        dict(
                            movie_id=r["canonicalId"], rating=r["rating"], timestamp=r["timestamp"]
                        )
                        for r in history
                    ],
                    "limit": 10,
                }
            pred = client.post(ml + path, json=direct).raise_for_status().json()
            titles = dict(
                db.execute(
                    'SELECT "canonicalId",title FROM "Movie" WHERE "canonicalId"=ANY(%s)',
                    ([x["movie_id"] for x in pred["items"]],),
                )
            )
            cases.append((api + path, payload, pred, titles))
        items[mode] = cases
    return items


def run(options):
    import psutil

    ml = os.environ["ML_SERVICE_URL"].rstrip("/")
    api = os.environ["VITE_API_BASE_URL"].rstrip("/")
    report = dict(series=[], started=time.time())
    options.report.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=12, trust_env=False) as client:

        def model():
            return client.get(ml + "/model/info").raise_for_status().json()

        with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
            meta = model()
            require(
                meta["ready"] and meta["version"] == VERSION and meta["movies"] == 1538596,
                "Wrong model",
            )
            require(
                db.execute(
                    'SELECT "verifiedRows", "catalogueSha256", "preprocessingSha256" FROM "CatalogSnapshot"'
                ).fetchall()
                == [(1538596, meta["catalogue_sha256"], meta["preprocessing_sha256"])],
                "Wrong catalogue",
            )
            cases = prepare(client, db, ml, api)

        def call(case):
            path, body, pred, titles = case
            rid = uuid4().hex
            start = time.perf_counter()
            try:
                r = client.post(path, json=body, headers={"x-request-id": rid})
                duration = elapsed(start)
                r.raise_for_status()
                require(r.headers.get("x-request-id") == rid, "Lost request ID")
                check_result(r.json(), pred, titles)
                return duration, None
            except (ValueError, KeyError, TypeError, httpx.HTTPError) as exc:
                return elapsed(start), str(exc)[:120]

        for group in cases.values():
            for case in group:
                require(call(case)[1] is None, "Warm-up failed")
        report["warm"] = model()

        def series(mode, workers, work, seconds=0):
            times = []
            errors = []
            with ThreadPoolExecutor(max_workers=workers) as pool:
                psutil.cpu_percent()
                start = time.perf_counter()
                started = time.time()
                if seconds:
                    while elapsed(start) < seconds * 1000:
                        for took, error in pool.map(call, work):
                            times.append(took)
                            if error:
                                errors.append(error)
                else:
                    for took, error in pool.map(call, work * options.repeats):
                        times.append(took)
                        if error:
                            errors.append(error)
                duration = elapsed(start) / 1000
                cpu = psutil.cpu_percent()
            row = dict(
                mode=mode,
                clients=workers,
                started=started,
                seconds=round(duration, 3),
                count=len(times),
                errors=len(errors),
                rps=round((len(times) - len(errors)) / duration, 2),
                host_cpu_percent=cpu,
                rss_mib=model()["rss_mib"],
                **percentiles(times),
            )
            print(json.dumps(row), flush=True)
            report["series"].append(row)
            options.report.write_text(json.dumps(report, indent=2), encoding="utf8")
            require(not errors, str(errors[:3]))

        for workers in options.clients:
            require(psutil.virtual_memory().available > 384 * 2**20, "Host memory pressure")
            for mode, work in cases.items():
                series(mode, workers, work)
        if options.sustain:
            mixed = [x for pair in zip(*cases.values(), strict=True) for x in pair]
            series("mixed", 4, mixed, options.sustain)


if __name__ == "__main__":
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--clients", nargs="+", type=int, choices=(1, 2, 4, 8, 16), default=[1, 2, 4, 8]
    )
    parser.add_argument("--repeats", type=int, choices=range(2, 51), default=10)
    parser.add_argument("--sustain", type=int, default=60)
    parser.add_argument("--report", type=Path, required=True)
    run(parser.parse_args())
