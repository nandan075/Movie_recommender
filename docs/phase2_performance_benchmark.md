# Phase 2 benchmarks

Use a disposable account and the local Compose deployment. Keep the production catalogue read-only in the original project and run the benchmark against the migrated copy. Set VITE_API_BASE_URL, BENCH_EMAIL and BENCH_PASSWORD in the caller's private environment. Use scripts/benchmark_phase2.py and distinct report paths under reports/local. The driver uses a fixed closed loop, reports nearest-rank P50, P95 and P99 latencies, and deactivates its account after success. Record route and client counts, errors, cache headers and service samples together. Compare cache hits with misses under the same configuration.

The [Phase 1 reference](phase1_performance_benchmark.md) measured 84.72 ms serial similar P95, 86.79 ms serial personalized P95 and 52.32 requests per second in a one-minute four-client mixed Docker run. Those anonymous preview routes and workload differ from authenticated Phase 2 traffic. Pool, host and WSL measurements are local engineering evidence.

## Measured on the real Docker stack

The driver completed 198 timed requests without errors. Concurrent samples use four clients. The broad cache-hit rows include setup effects. The fresh personal cache miss took 94.12 ms. The median repeated authenticated request took 52.98 ms and all 40 repeated requests hit Redis. The miss is one observation and the concurrency differs. The cached rate therefore should not be treated as a general speedup. On search the initial miss and in-flight joiners drove the high tail. Peak login latency also came from a short four-request series.

| Sample | Requests / clients | P50 / P95 / P99 (ms) | Requests/s | Errors | Cache hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| login | 4 / 1 | 80.46 / 2166.60 / 2166.60 | 1.66 | 0 | 0 |
| search warm | 40 / 4 | 6.07 / 2066.84 / 2074.26 | 19.24 | 0 | 39 |
| movie miss first | 1 / 1 | 12.50 / 12.50 / 12.50 | 74.33 | 0 | 0 |
| movie repeated | 40 / 4 | 13.08 / 23.38 / 24.42 | 268.64 | 0 | 40 |
| movie distinct | 20 / 1 | 12.10 / 20.77 / 25.22 | 69.14 | 0 | 0 |
| rating write | 1 / 1 | 84.54 / 84.54 / 84.54 | 11.68 | 0 | 0 |
| rating repeat | 25 / 1 | 67.07 / 74.26 / 93.62 | 15.07 | 0 | 0 |
| watchlist create | 1 / 1 | 55.76 / 55.76 / 55.76 | 17.72 | 0 | 0 |
| watchlist item | 25 / 1 | 13.69 / 19.91 / 19.97 | 71.04 | 0 | 0 |
| personal cold | 1 / 1 | 94.12 / 94.12 / 94.12 | 10.56 | 0 | 0 |
| personal warm | 40 / 4 | 52.98 / 71.17 / 79.94 | 70.96 | 0 | 40 |

The 15-job BullMQ burst completed within 80 ms of its first submission. Job execution was 6 ms median, 8 ms P95 and 8 ms P99, with a single worker and empty or small cleanup batches. The burst rate of about 188 jobs/s reflects this short run.

Both catalogue queries selected the new partial indexes with LIMIT 20. PostgreSQL reported 0.565 and 0.520 ms of execution for popularity and year in the first diagnostic, and 0.272 and 1.078 ms after backend startup. Planning time and HTTP transport are separate. These samples used the copied full 1,538,596-row catalogue.

## Startup and laptop capacity

FastAPI reported 86.01 s load, 13.63 s warm-up and 102.29 s worker startup. During one cold request overlapping the build aftermath, the model took about 6.4 s to score and NestJS returned 504 at the 4.5-second test deadline. The successful run used a private seven-second setting. The default upstream deadline remains 2.5 s and the measured high-pressure run exceeded it.

During the sampled build, migration and serving period WSL reached 7,238 MiB used and 2,048 MiB swap. Windows reached 14,763 MiB used and a 75.5% CPU sample. Observed peak cgroup working sets in MiB were FastAPI 6,326, PostgreSQL 611, Redis 23, NestJS 238 and the static frontend 10. These peaks occurred at different times. The worker reported 6,287 MiB peak process RSS. No OOM kill occurred. The whole stack handled short single-user verification. Full swap occupancy and cold latency leave little headroom for development builds, replay or additional workers on the same 16 GB machine.

A comparable sustained Phase 2 mixed soak and multi-hour capacity evaluation were outside these samples. Keep one inference worker and one queue slot. Run builds and offline replay separately from inference.
