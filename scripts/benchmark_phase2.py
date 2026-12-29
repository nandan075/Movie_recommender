"""Bounded authenticated benchmark. Supply the disposable user via environment."""

import argparse
import json
import os
import ssl
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from benchmark import percentiles

VERSION = "cinematch-08-ecc3331475380f9d"


def run(output, extended=False):
    api = os.environ["VITE_API_BASE_URL"].rstrip("/")
    credentials = {"email": os.environ["BENCH_EMAIL"], "password": os.environ["BENCH_PASSWORD"]}
    timings = {}
    ca = os.getenv("CINEMATCH_CA")
    verify = ssl.create_default_context(cafile=ca) if ca else True
    with httpx.Client(base_url=api, timeout=15, trust_env=False, verify=verify) as client:

        def sample(name, method, path, count, concurrent=1, body=None, headers=None, status=200):
            def once(_):
                start = time.perf_counter()
                try:
                    result = client.request(
                        method, path.format(i=800000 + _), json=body, headers=headers
                    )
                    return (
                        (time.perf_counter() - start) * 1000,
                        result.status_code,
                        result.headers.get("X-Cache", ""),
                    )
                except httpx.HTTPError:
                    return (time.perf_counter() - start) * 1000, 0, ""

            start = time.perf_counter()
            with ThreadPoolExecutor(max_workers=concurrent) as pool:
                rows = list(pool.map(once, range(count)))
            errors = sum(r[1] != status for r in rows)
            timings[name] = {
                **percentiles([r[0] for r in rows]),
                "errors": errors,
                "requests": count,
                "clients": concurrent,
                "rps": round((count - errors) / (time.perf_counter() - start), 2),
                "cache_hits": sum(r[2] == "HIT" for r in rows),
                "cache_misses": sum(r[2] == "MISS" for r in rows),
            }

        sample("login", "POST", "/auth/login", 4, body=credentials)
        login = client.post("/auth/login", json=credentials).raise_for_status().json()
        headers = {"Authorization": "Bearer " + login["accessToken"]}
        sample("search_warm", "GET", "/movies?q=interstellar", 40, 4)
        sample("movie_miss_first", "GET", "/movies/123", 1)
        sample("movie_repeated", "GET", "/movies/123", 40, 4)
        sample(
            "similar_first",
            "POST",
            "/recommendations/similar",
            1,
            body={"canonicalId": 300123, "limit": 6},
        )
        sample(
            "similar_repeat",
            "POST",
            "/recommendations/similar",
            20,
            4,
            body={"canonicalId": 300123, "limit": 6},
        )
        sample("movie_distinct", "GET", "/movies/{i}", 20)
        sample(
            "rating_write",
            "PUT",
            "/movies/0/rating",
            1,
            body={"value": 4},
            headers=headers,
            status=204,
        )
        sample(
            "rating_repeat",
            "PUT",
            "/movies/0/rating",
            25,
            body={"value": 4},
            headers=headers,
            status=204,
        )
        sample(
            "watchlist_create",
            "POST",
            "/users/me/watchlists",
            1,
            body={"name": "Benchmark"},
            headers=headers,
            status=201,
        )
        listing = client.get("/users/me/watchlists", headers=headers).raise_for_status().json()[0]
        sample(
            "watchlist_item",
            "PUT",
            "/users/me/watchlists/" + listing["id"] + "/items/0",
            25,
            headers=headers,
            status=204,
        )
        body = {"limit": 10}
        sample("personal_cold", "POST", "/recommendations/me", 1, body=body, headers=headers)
        sample("personal_warm", "POST", "/recommendations/me", 40, 4, body=body, headers=headers)
        if extended:
            sample("browse", "GET", "/movies?sort=popular", 40, 4)
            workloads = [
                ("GET", "/movies?sort=popular", None),
                ("GET", "/movies?q=interstellar", None),
                ("GET", "/movies/123", None),
                ("POST", "/recommendations/me", body),
            ]

            def mixed(index):
                method, path, payload = workloads[index % len(workloads)]
                start = time.perf_counter()
                try:
                    response = client.request(method, path, json=payload, headers=headers)
                except httpx.HTTPError:
                    return (time.perf_counter() - start) * 1000, 0, ""
                return (
                    (time.perf_counter() - start) * 1000,
                    response.status_code,
                    response.headers.get("X-Cache"),
                )

            start = time.perf_counter()
            with ThreadPoolExecutor(4) as pool:
                rows = list(pool.map(mixed, range(80)))
            errors = sum(status != 200 for _, status, _ in rows)
            timings["mixed"] = {
                **percentiles([ms for ms, _, _ in rows]),
                "errors": errors,
                "requests": len(rows),
                "clients": 4,
                "rps": round((len(rows) - errors) / (time.perf_counter() - start), 2),
                "cache_hits": sum(cache == "HIT" for _, _, cache in rows),
                "cache_misses": sum(cache == "MISS" for _, _, cache in rows),
            }
        result = client.post("/recommendations/me", json=body, headers=headers).raise_for_status()
        assert result.json()["version"] == VERSION
        client.delete("/users/me", headers=headers).raise_for_status()
    output.write_text(json.dumps(timings, indent=2), encoding="utf8")
    print(json.dumps(timings, indent=2))
    if any(v["errors"] for v in timings.values()):
        raise SystemExit("Benchmark reported errors")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--extended", action="store_true", help="Include browse and mixed activity")
    args = parser.parse_args()
    run(args.output, extended=args.extended)
