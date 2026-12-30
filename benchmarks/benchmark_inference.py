"""Measure the installed CPU package with the reviewed local Notebook 08 bundle."""

import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np
import psutil
from threadpoolctl import threadpool_limits

from cinematch import CineMatch
from cinematch.release import approved


def measure(call, inputs, count):
    times = []
    for i in range(count):
        started = perf_counter()
        results = call(inputs[i % len(inputs)])
        times.append((perf_counter() - started) * 1000)
        ids = [item["movie_id"] for item in results]
        assert len(ids) == len(set(ids)) == 10
    return {
        "requests": count,
        **{f"p{p}_ms": round(float(np.percentile(times, p)), 2) for p in (50, 95, 99)},
    }


def peak_rss(process):
    mem = process.memory_info()
    if hasattr(mem, "peak_wset"):
        return mem.peak_wset
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024


def benchmark(root, count):
    process = psutil.Process()
    host = psutil.virtual_memory()
    manifest = approved(root)
    storage = (
        sum(row["bytes"] for row in manifest["artifacts"]) + (root / "manifest.json").stat().st_size
    )
    with threadpool_limits(limits=4):
        started = perf_counter()
        model = CineMatch.from_artifacts(root)
        load_s = perf_counter() - started
        rss_loaded = process.memory_info().rss
        inputs = [rec["movie_id"] for rec in model.recommend_new_user(top_k=20)]
        histories = [
            [{"movie_id": movie_id, "rating": 4.5} for movie_id in inputs[i : i + 3]]
            for i in range(0, 18, 3)
        ]
        assert model.recommend_user([])[0]["strategy"] == "popular"
        assert model.recommend_user(histories[0][:1])
        cold = next(
            movie
            for title in ("Interstellar", "Voyage", "Space")
            for movie in model.search_movies(title, top_k=50)
            if not movie.has_collaborative_training
        )
        cold_result = model.recommend_movie(cold.movie_id)
        assert cold_result and cold.movie_id not in {x["movie_id"] for x in cold_result}
        model.recommend_movie(inputs[0])
        model.recommend_user(histories[0])
        movie = measure(model.recommend_movie, inputs, count)
        personal = measure(model.recommend_user, histories, count)
    return {
        "model": model.version,
        "catalogue_rows": model.catalogue_size,
        "artifact_bytes": storage,
        "load_s": round(load_s, 2),
        "rss_after_load_mib": round(rss_loaded / 2**20, 2),
        "peak_rss_mib": round(peak_rss(process) / 2**20, 2),
        "linux_or_windows_host_ram_mib": round(host.total / 2**20, 2),
        "movie": movie,
        "personalized_three_ratings": personal,
        "cold_seed_id": cold.movie_id,
        "cold_seed_strategy": cold_result[0]["strategy"],
        "cold_result_count": len(cold_result),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    parser.add_argument("--requests", type=int, default=100)
    args = parser.parse_args()
    if args.requests < 1:
        parser.error("--requests must be positive")
    print(json.dumps(benchmark(args.artifact_dir, args.requests), indent=2))


if __name__ == "__main__":
    main()
