# Production performance and capacity

29 December 2026. Measured from Windows against the production-mode HTTPS gateway in Ubuntu WSL2. The complete catalogue and the private, read-only Notebook 08 bundle ran with one CPU worker. The benchmark used an isolated demo database, fresh disposable account, a trusted local certificate and at most four concurrent clients. Launch, real-data replay, browser verification and controlled recovery ran separately from the timed traffic. The auth limit was raised only for the local smoke and benchmark.

| Workload | Requests | Clients | P50 / P95 / P99 ms | Successful requests/s | Errors | X-Cache hits / misses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| login | 4 | 1 | 51.35 / 2100.33 / 2100.33 | 1.78 | 0 | 0 / 0 |
| search warm | 40 | 4 | 5.09 / 2019.65 / 2033.70 | 19.65 | 0 | 39 / 1 |
| movie miss first | 1 | 1 | 13.42 / 13.42 / 13.42 | 71.47 | 0 | 0 / 1 |
| movie repeated | 40 | 4 | 7.53 / 11.46 / 13.56 | 496.74 | 0 | 40 / 0 |
| similar first | 1 | 1 | 2115.07 / 2115.07 / 2115.07 | 0.47 | 0 | 0 / 1 |
| similar repeat | 20 | 4 | 54.94 / 59.87 / 60.87 | 71.19 | 0 | 20 / 0 |
| movie distinct | 20 | 1 | 7.46 / 8.38 / 11.43 | 128.99 | 0 | 0 / 20 |
| rating write | 1 | 1 | 81.54 / 81.54 / 81.54 | 12.17 | 0 | 0 / 0 |
| rating repeat | 25 | 1 | 55.32 / 60.70 / 107.97 | 17.67 | 0 | 0 / 0 |
| watchlist create | 1 | 1 | 56.65 / 56.65 / 56.65 | 17.49 | 0 | 0 / 0 |
| watchlist item | 25 | 1 | 11.83 / 13.31 / 30.15 | 78.98 | 0 | 0 / 0 |
| personal cold | 1 | 1 | 657.40 / 657.40 / 657.40 | 1.52 | 0 | 0 / 1 |
| personal warm | 40 | 4 | 52.58 / 58.90 / 91.65 | 73.29 | 0 | 40 / 0 |
| browse | 40 | 4 | 7.41 / 11.10 / 11.83 | 475.29 | 0 | 36 / 1 |
| mixed | 80 | 4 | 4.89 / 55.18 / 57.56 | 219.41 | 0 | 80 / 0 |

The benchmark returned **339/339 expected statuses**, with 255 hits and 25 misses on the 280 responses marked `HIT` or `MISS` (91.07% hits). Concurrent requests that joined an in-progress fill and responses without cache markers are excluded from that denominator. Each row is a short workload segment. Four-client mixed load reached 219.41 requests/s at 55.18 ms P95 and 57.56 ms P99, with 0/80 errors. The mixed loop used already warmed browse, details, search and member recommendation keys. It does not measure sustainable load or new-user inference capacity. The few nearest-rank tail samples include roughly two-second first-request spikes in login and search.

| Comparable observation | Phase 3 | Phase 4 |
| --- | ---: | ---: |
| Six-service Compose readiness | 203 s | 156 s |
| Worker process readiness | 197.60 s | 93.22 s |
| Model load / built-in warm-up | 184.11 / 10.70 s | 84.78 / 6.62 s |
| First similar-cache miss | 5,935.54 ms | 2,115.07 ms |
| First member personalized-cache miss | 2,230.70 ms | 657.40 ms |
| Cached member recommendation P95, 40 calls at four clients | 60.13 ms | 58.90 ms |
| WSL swap high-water | 2,048 MiB | 2,047.33 MiB |

Phase 3 also observed an earlier 9.78 s cold inference that exceeded the API budget. Phase 4 booted with a staged ready gate and reused the frozen CPU image. Host page-cache and swap state varied. The time differences are observations from two bounded runs. Phase 4 deliberately waits for model readiness before opening the edge. Static JS and CSS use immutable caching while HTML revalidates. [Phase 3 baseline](phase3_performance_benchmark.md)

Direct warm FastAPI calls from inside the ML container bypassed NestJS and its cache. Eight similar requests had a 12.20 ms median and a 28.58 ms maximum. Eight empty-history personalized requests had a 4.21 ms median and a 4.67 ms maximum. These paths use the selected frozen policies and exclude public transport and PostgreSQL hydration. The first similar and member miss in the table measures what a user sees through the local gateway.

The benchmark peak was 5,944 MiB WSL used memory, 6,359.20 MiB for the peak ML cgroup working set, and 2,047.33 MiB swap. Startup reached 6,839 MiB WSL used and 15,331.57 MiB Windows host used. The sampler observed zero cgroup or host OOM kills during startup and benchmark. Keep the host dedicated during demonstrations. The Linux and Windows readings use different memory definitions and should be interpreted separately. [Resource details](phase4_resource_audit.md)

The single BullMQ worker completed the 15-job maintenance sample in 75 ms, with a median job execution time of 6 ms. A deliberately invalid job transitioned to failed after three attempts and took 1,535 ms with exponential backoff. Duplicate submission with the same job ID reused the original job. No automatic load generation ran against cloud or tunnel endpoints.
