# Phase 3 local performance

The sample used the full catalogue and Notebook 08, Windows-to-WSL forwarding, the real HTTPS proxy and a private test account. Each row is a separate bounded workload. Use scripts/benchmark_phase2.py with a new disposable account and an unused output path. Set VITE_API_BASE_URL, BENCH_EMAIL and BENCH_PASSWORD privately. CINEMATCH_CA accepts a trusted test certificate path for loopback verification.

| Workload | Requests | Clients | P50 / P95 / P99 ms | Requests/s | Errors | Cache hits / misses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| login | 4 | 1 | 46.16 / 2130.91 / 2130.91 | 1.74 | 0 | 0 / 0 |
| search warm | 40 | 4 | 6.13 / 2055.94 / 2059.74 | 19.39 | 0 | 39 / 1 |
| movie miss first | 1 | 1 | 9.29 / 9.29 / 9.29 | 100.34 | 0 | 0 / 1 |
| movie repeated | 40 | 4 | 8.34 / 15.43 / 15.69 | 430.27 | 0 | 40 / 0 |
| similar first | 1 | 1 | 5935.54 / 5935.54 / 5935.54 | 0.17 | 0 | 0 / 1 |
| similar repeat | 20 | 4 | 50.98 / 2044.21 / 2048.33 | 9.75 | 0 | 20 / 0 |
| movie distinct | 20 | 1 | 9.84 / 12.08 / 15.48 | 98.31 | 0 | 0 / 20 |
| rating write | 1 | 1 | 60.63 / 60.63 / 60.63 | 16.31 | 0 | 0 / 0 |
| rating repeat | 25 | 1 | 58.16 / 63.60 / 66.25 | 17.13 | 0 | 0 / 0 |
| watchlist create | 1 | 1 | 58.05 / 58.05 / 58.05 | 16.95 | 0 | 0 / 0 |
| watchlist item | 25 | 1 | 20.26 / 25.24 / 28.21 | 52.59 | 0 | 0 / 0 |
| personal cold | 1 | 1 | 2230.70 / 2230.70 / 2230.70 | 0.45 | 0 | 0 / 1 |
| personal warm | 40 | 4 | 54.20 / 60.13 / 69.95 | 71.26 | 0 | 40 / 0 |

There were 219 timed requests and zero errors in this pass. Cacheable samples had 139 hits and 24 misses. Single-request rows are individual observations. The P99 of the short series can be the slowest request. Earlier Chrome requests encountered two cold 504 responses. The model took 9.78 seconds on the first of these and the caller's shared seven-second budget expired. After warming, the same catalogue seed returned six ranked results at 217 ms and 16 ms on two consecutive calls. The shorter number included a cache hit. Errors remain visible in the UI with a retry control.

A single-slot BullMQ worker processed 15 small maintenance jobs within 175 ms after Redis and NestJS restarted. The per-job median was 9 ms. This was a short recovery sample during model reload.

The [Phase 2 sample](phase2_performance_benchmark.md) reported 71.17 ms P95 on repeated personalized calls, compared with 60.13 ms here. The environments, proxy path and cache states differ. Short tail spikes, especially the four-client search and similar samples, make broad latency improvement claims inappropriate.

FastAPI reported 184.11 seconds of model loading and 10.70 seconds of warm-up. Worker readiness took 197.60 seconds. All six health checks settled 203 seconds after Compose startup. Peak process RSS was 6,330 MiB. Over the startup and serving samples Linux used up to 7,106 MiB and reached its 2,048 MiB swap limit. Peak container working sets in MiB were FastAPI 6,447, NestJS 256, PostgreSQL 176, proxy 23, Redis 23 and frontend 12. These are separate sampled peaks. The Windows host used up to 15,283 MiB and one aggregated CPU sample reached 97.6%. No OOM kills were reported. A single worker can serve the demo after boot, but first requests and multitasking on this laptop have little memory margin. Keep builds and offline replay separate from serving. Sustained production capacity requires a separate test on the target host.
