# CineMatch Phase 1 final acceptance

27 December 2026 · CPU-only Windows laptop · [Integration branch](https://github.com/nandan075/Movie_recommender/tree/feature/phase1-inference-integration)

## Decision

**Ready for human review for a single-user laptop deployment.** The previous blocker was running the full pipeline inside WSL2. The real catalogue, pinned model, production UI and API ran together. The main operating constraint is memory during loading and offline replay. Run one inference process and schedule offline jobs separately. Approval of this report and the dependent changes must precede merging or starting Phase 2.

## Work completed

| Task | Outcome and evidence |
| --- | --- |
| A · Audit | Started clean at fa8ca34, synchronized with origin. Inspected source, roadmap, prior verification, Git history, Compose, ignored files, model, database, CPU, disk, virtualisation and RAM. |
| B · Environment | Installed the Ubuntu Docker packages in the existing WSL2 distribution. Retained the VM resource limits. See [host settings and reproduction](phase1_docker_verification.md). |
| C · Deployment | All four services reached healthy with the compiled React app, NestJS, FastAPI and the complete PostgreSQL 17 database. |
| D · Resources | Captured startup and sustained service, VM and host memory, swap, CPU and OOM indicators. Changed mount location and added measured warm-up. |
| E · Integration | Chrome and HTTP checks covered real titles, both recommendation types, pagination, empty results, validation and outages. |
| F · Regression | Both 2,500-query cohorts reproduced the saved rankings, scores and metrics within the limits below. |
| G · Performance | [Benchmark](phase1_performance_benchmark.md) includes native and Docker percentiles, rates and costs through 16 clients. |
| H · Recovery | Verified independent failures and recovery, stop, start, restart, model reload, persistence and shutdown. |
| I · Tests | 108 distinct automated cases passed. Additional real-data checks and builds are accounted for below. |
| J · Documentation | Updated the eight existing guides and added the Docker runbook, performance study and this decision record. |
| K · Delivery | Feature branch, commit list and PR references appear below. No merge, release or tag is part of acceptance. |

## Correctness and provenance

The reviewed version remains **cinematch-08-ecc3331475380f9d**. Semantic retrieval uses 384-dimensional embeddings and FAISS. Matrix factorization uses 64-dimensional factors. The hybrid pipeline uses the optimized retrieval and ranking stages. Movie requests use rollback and personal requests use sparse_0. No weights, model selection, inference policies or original exports changed. Notebook 09 remains experimental.

- The [assembly record](phase1_completion_report.md#c-model-verification) lists provenance and input files. The review covered the 08 manifest and its 16 entries, 19 source digests, upstream files and the pinned deployment. The assembled directory is 5,523,289,381 bytes including its manifest. The WSL copy has a byte-identical manifest. Loading verifies the runtime payloads.
- The [replay command](phase1_docker_verification.md#replay-and-start) ran the engine in a one-off CPU container with the same read-only release, replacing the HTTP command and stopping the online worker. Frozen query times and historical user IDs are unavailable through the public preview endpoints. The full run took about 322 seconds. This tests ranking independently of HTTP. The subsequent changes were to the mount location and HTTP startup warm-up. No engine, payload or replay logic changed after the run.
- All 2,500 movie and 2,500 personal queries matched their reference key sets and exact top-ten order, consistent with the earlier Windows replay. All scores were finite. Saved NDCG@10 was 0.075294 for movie and 0.214135 for personal. Candidate recall was 25.86% and 17.13%, respectively. Score tolerance was 1e-6 absolute and 1e-5 relative. NDCG@10 and candidate recall errors were at most 1e-10.
- **Cold-start quality remains limited.** The saved evaluation recorded zero relevant cold items at ten against 66,105 movie and 33,027 personal cold targets. Successful fallback means the existing policy still runs. It does not establish good discovery for new titles.

## Database and API

The fresh Compose import inserted 1,538,596 canonical rows in 358.37 seconds, using 4,000-row batches. Reported database size was 1,334,392,499 bytes. Rejections, duplicate rows and missing movies were all zero. The importer omitted 8,793 optional ambiguous or malformed IMDb associations. The native instance remained separate. Its earlier repeat import changed zero rows.

A streaming comparison across both source mappings and the database matched every canonical ID and source key. IDs span 0 through 1,538,595. The comparison digest was `1b291c2161fbfb7acd25e0c8d416b28eb885d750cba7489631a6007bbb636f72`. All 1,421 unique movie-route and 731 personal-route IDs from the historical results resolved. Restart checks re-read the verified count and both snapshot fingerprints.

| Identity | SHA-256 |
| --- | --- |
| Catalogue | `6e43ae89f7ab176d423da79c92c44c6b87ae0854ff55871a004c44371047ab7f` |
| Preprocessing | `90847b4e36d41019b63679de703c24ed38854c23ef5575f8c3f920392998b68d` |

Chrome exercised the built UI, observed loading under controlled latency, paginated forward and back, searched, displayed no matches, opened details and rendered both real recommendation lists. A separate outage run exercised the error state. Six invalid payload/ID checks returned the expected 400, 404 or 422 with request correlation. Empty history returned ten popularity results. The live checks compared 24 lists of ten items with direct inference and SQL. The load driver also compared canonical ID, order, rank, score, strategy, title and model version on every timed recommendation.

## Test accounting

| Automated suite | Passed | Failed | Skipped | Blocked |
| --- | ---: | ---: | ---: | ---: |
| ML pipeline | 35 | 0 | 0 | 0 |
| Catalogue and PostgreSQL | 14 | 0 | 0 | 0 |
| Acceptance harness | 8 | 0 | 0 | 0 |
| NestJS unit and integration | 27 | 0 | 0 | 0 |
| React | 5 | 0 | 0 | 0 |
| FastAPI including failed warm-up | 19 | 0 | 0 | 0 |
| Total | 108 | 0 | 0 | 0 |

The original 99 cases, eight harness tests and one startup test are counted once. The FastAPI suite and Ruff were rerun after the warm-up change. Separate checks passed for both ESLint and TypeScript runs, Ruff lint and formatting, both JavaScript production builds, Prisma client generation and two migrations, Compose build and health, browser workflows, historical replay and live requests. Browser and load samples are excluded from the 108. See [development setup](development_setup.md) for suite commands. Use a dedicated test database.

An initial temporary-directory access error was resolved with an isolated test directory. Browser observation needed controlled network latency to observe the transient loading state. The benchmark exposed a cold first-call timeout, addressed below. Remaining warnings concern Prisma configuration, Starlette's test client and SWIG. No final suite was skipped or blocked.

## Host and performance results

The Lenovo laptop has an 8-core, 16-thread AMD Ryzen 7 170 and 16 GB installed RAM. Ubuntu 26.04 runs under WSL2 2.7.11 with Docker 29.1.3 and Compose 2.40.3. We kept 7,531 MiB VM RAM and 2,048 MiB swap. Windows required no reboot. The [runbook](phase1_docker_verification.md) records the Ubuntu package installation, private environment file, loopback ports, Docker network, named PostgreSQL volume and optional Linux mount.

| Measurement | Native | Docker |
| --- | ---: | ---: |
| Model load | 57.76 s | 66.08 s |
| Worker startup including warm-up | 59.68 s | 71.18 s |
| Model peak RSS | 6,503 MiB | 6,307 MiB |
| End of mixed test RSS | 3,396 MiB | 5,114 MiB |
| Windows startup peak / mixed median | 13,926 / 13,092 MiB | 14,238 / 13,431 MiB |
| SQL lookup P95 | 0.30 ms | 1.63 ms |
| Similar API P95, serial six results | 53.70 ms | 84.72 ms |
| Personal API P95, serial six results | 48.43 ms | 86.79 ms |
| Mixed CPU / throughput | 18.8% / 62.42 req/s | 28.0% / 52.32 req/s |
| Mixed P50 / P95 / P99 | 51.23 / 100.65 / 126.51 ms | 71.95 / 110.51 / 131.89 ms |

The table below gives **P95 milliseconds / successful requests per second** for ten-result requests. Each route used 120 calls per client level. The four-client mixed test ran separately for one minute.

| Clients | Native similar | Docker similar | Native personal | Docker personal |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 55.9 / 30.91 | 86.5 / 14.45 | 41.1 / 33.10 | 88.5 / 14.81 |
| 2 | 71.6 / 53.94 | 90.8 / 29.63 | 46.8 / 55.46 | 81.5 / 31.79 |
| 4 | 128.1 / 51.09 | 124.7 / 47.50 | 90.1 / 64.81 | 93.8 / 56.87 |
| 8 | 247.8 / 43.38 | 212.7 / 51.21 | 129.5 / 71.52 | 236.8 / 44.14 |
| 16 | 375.2 / 53.54 | 356.3 / 52.00 | 250.8 / 72.14 | 394.8 / 52.06 |

Across 4,968 native and 4,344 Docker timed requests there were zero errors. Docker mixed throughput was 16.2% lower and P95 was 9.8% higher. At 16 clients queueing dominated the response. HTTP profiling found a significant delay on the Windows forwarding path. Read the [complete benchmark](phase1_performance_benchmark.md) for distributions, per-service memory, CPU usage, sampling methods, controls and overhead.

Moving a private, verified copy to the WSL filesystem reduced load time from 161.08 s to 66–81 s across three runs with warm-up. It costs 5.14 GiB extra disk. During the mixed minute, worker RSS fell 190 MiB on Windows and 8 MiB inside Docker. WSL swap reached 2,029 MiB. The VM moved only 1.28 MiB in and 7.84 MiB out during that minute, with much more paging during boot and replay. This passes short local use for one worker with little swap margin. Keep the original artifacts, avoid running both stacks simultaneously, and watch paging during longer workloads.

## Failure and recovery evidence

- With PostgreSQL stopped, API liveness returned 200 and readiness returned 503. Starting PostgreSQL and then restarting it preserved the full catalogue, verified row count, IDs and fingerprints. API calls recovered.
- With FastAPI stopped, both recommendation endpoints returned 503. The same NestJS container recovered after the worker returned. Missing and incompatible artifacts left the ML process live with readiness and prediction returning 503. The service only publishes the engine after pin, shape, policy and warm-up checks.
- The first personal and similar executions can fault in mapped pages. On the initial Linux copy a similar prediction took 4.04 seconds, yielding a 504 through the 2.5-second gateway deadline. The worker now executes a similar query and a three-event personal query before becoming ready. It discards both outputs. Warm-up consumed 4.27, 2.41 and 3.04 seconds on three subsequent boots. First real six-result requests returned 200 in 0.85, 1.56 and 2.20 seconds through the local API. The last has limited margin. No gateway deadline changed.
- Compose stop, start and restart passed. All four health checks passed together. Process inspection found one Python server behind docker-init and the model bind mount was read-only. The Uvicorn logs showed one server per boot and explicit shutdown completion. On stop, PostgreSQL and Nginx exited 0. NestJS and Uvicorn exited 143 on SIGTERM, with shutdown hooks enabled. No OOM kills or forced SIGKILL occurred.
- Readiness during boot requires care. The ML socket can refuse connections before lifespan startup returns. NestJS depends on a healthy database and a started worker. Its readiness alone is insufficient to certify recommendations. Poll all four health states.

## Constraints and trade-offs

One worker avoids a second model allocation. The existing read-only memory map, NumPy arrays, four OpenMP threads, single BLAS threads and serialized ranking were retained. Further lazy loading could put latency back on the first request. The Prisma pool and one batched metadata lookup per ranking were retained. No evidence warranted additional database services, a larger connection pool, shared buffer changes or parallel ranking processes. Import-only query planner settings do not affect serving.

The frontend build now ships compiled assets and an unprivileged Nginx runtime. The resource table compares it with the native preview process. The environments and metrics differ, so this comparison alone cannot isolate the effect of Nginx. No additional runtime service was introduced.

The one-minute workload checks short-term stability. It cannot establish multi-hour leak freedom, high availability or production concurrency. Preserve spare Windows memory, avoid concurrent rebuilds, keep offline replay separate and monitor swap I/O. This is a local preview with loopback ports. Internet deployment and authentication are outside this acceptance scope.

## Running locally

For first-time installation, model preparation, checksums, migrations, import, replay and troubleshooting follow the [Docker runbook](phase1_docker_verification.md). This laptop already has private settings, verified models and a persistent catalogue. Open Ubuntu using `wsl.exe -d Ubuntu` and run the following from the repository root.

```bash
envfile="$HOME/.config/cinematch/phase1.env"
dc() { sudo docker compose --env-file "$envfile" -p cinematch "$@"; }
sudo systemctl start docker
dc up -d --wait --wait-timeout 480
dc ps
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:3000/api/v1/health/ready
```

Keep Ubuntu open and visit [the UI](http://localhost:5173) in Windows. Use `dc stop` when finished. Retain the named volume, both private model directories and the source exports. See the [placement notes](phase1_learning_notes.md) for the request path, failure isolation, indexing and memory accounting.

## Changes and delivery

This pass changed 22 paths.

- Packaging and readiness use `docker-compose.yml`, `frontend/Dockerfile`, `frontend/nginx.conf`, `ml-service/app/main.py` and `ml-service/tests/test_recommendations.py`.
- Verification uses `scripts/browser-smoke.mjs`, `scripts/check.py`, `scripts/loadtest.py`, `scripts/resources.py`, `scripts/release08.py` and `scripts/test_acceptance.py`.
- Documentation includes `README.md` and the API conventions, catalogue import, deployment preparation, development setup, full-stack architecture, Phase 1 completion and learning notes under `docs/`. New guides are `phase1_docker_verification.md`, `phase1_performance_benchmark.md` and this file.

The main comparison includes the legacy app replacement, notebooks, ML modules, services and earlier integration work. The seven foundation commits end at 8878e7e. Four experimental commits end at 7f0d047. The eight prior integration commits run from a3be593 through fa8ca34. This acceptance pass preserves their history. Review the [foundation](https://github.com/nandan075/Movie_recommender/pull/1), [Notebook 09](https://github.com/nandan075/Movie_recommender/pull/2) and [inference integration](https://github.com/nandan075/Movie_recommender/pull/3) in dependency order. The integration PR targets the Notebook 09 branch so its diff starts at 7f0d047. Review of that code does not select its model.

| Commit | Change |
| --- | --- |
| deaa507 | Build production frontend and align Compose probes |
| e1db795 | Add validated concurrent workloads and resource sampling |
| 561a831 | Check read-only replay and browser states |
| be702d6 | Warm both inference routes before readiness |
| e746fa1 | Document WSL installation, recovery and architecture |
| 7eac955 | Record the laptop comparison |
| This report | Publish the acceptance decision and update the earlier handoff |

Private environment files, data, database storage, model payloads, caches, dependencies and local logs remain outside Git. The container contexts exclude sensitive runtime files. The final branch tip and remote synchronization are available in the PR and handoff. No history was rewritten.

**Recommendation** — Review the three changes together, then merge in dependency order if the local resource and cold-start limitations are acceptable. Suggested future tag is `v0.1.0-phase1` on the approved merged commit. Do not begin Phase 2 before explicit approval.
