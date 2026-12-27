# CineMatch Phase 1 completion report

**Historical snapshot from 24 December 2026**

Phase 1 is closed. See the [closure report](phase1_closure_report.md) for the merged baseline, verification results and deployment instructions.

The [27 December acceptance report](phase1_final_acceptance.md) supersedes the test counts and Docker status below. The full deployment has since passed the 5,000-query replay and real catalogue checks. Use the [current runbook](phase1_docker_verification.md) for the persistent WSL setup.

The three missing downloads were supplied and verified. The Windows CPU stack now serves the full Notebook 08 release and catalogue. Local regression, browser and performance checks passed. The earlier Compose test covered disabled inference and a fixture database. Loaded-model Compose verification remains open. No training, challenger promotion or Phase 2 work took place.

## A. Initial repository audit

The clean starting branch was `feature/notebook09-cold-start` at `7f0d047b9bb695bbff58220204c69fe0f38c9f0d`, matching its local tracking reference. Origin was `https://github.com/nandan075/Movie_recommender`. There were no staged, unstaged or untracked changes. The existing ML and foundation branches ended at `2b3b965` and `8878e7e`.

The repository already contained notebooks 01–09, Python ranking and assembly code, a Prisma schema, an importer, health probes, a NestJS preview, a React shell, Compose definitions and tests. The [historical handoff](phase1_report.md) covered the foundation. The current Phase 1 scope adds search, details, inference, enrichment, deployment checks and performance evidence. No separate roadmap file was found. The prior architecture described the recommendation call as future work.

The gaps were a release-specific validation path, both HTTP prediction contracts, catalogue completion checks, browser integration, live Docker evidence, latency instrumentation and full-data verification. The initial audit found the reviewed archives from 04 through 09. Searches of the project, local downloads, likely user data directories and caches found only small test inputs for the earlier stages.

## B. Implementation summary

| Area | Files and decisions |
| --- | --- |
| Release and FastAPI | `scripts/release08.py`, `ml-service/app/{release,config,engine,main}.py` and service tests. Reused the original assembler and resident engine. Added a pinned manifest, model metadata, validation, startup and shutdown handling, request correlation and per-call timing. |
| Catalogue | `backend/prisma/schema.prisma`, migration `202612220001_catalog_readiness`, `scripts/catalog.py`, `scripts/test_database.py` and `backend/src/movies/movies.module.ts`. Added source pinning, import locking, a completion count, literal title search and canonical ID cursors. |
| Backend | `backend/src/app.module.ts`, `config/environment.ts` and `recommendations/recommendations.module.ts` under backend/src, plus `backend/test/api.spec.ts`. Added bounded calls, validation, failure mapping and ordered batch enrichment. |
| UI | `frontend/src/{App.tsx,App.test.tsx,api.ts,styles.css}`. Kept the existing visual design. Added search, paging, details, similar titles and a one-movie five-star preview. It stores no rating. Empty, loading, error and unavailable states are distinct. |
| Operations | Root and service environment examples, `.dockerignore`, `docker-compose.yml`, `ml-service/Dockerfile`, `ml-service/engine.txt`, `scripts/benchmark.py` and `scripts/browser-smoke.mjs`. The CPU runtime is optional, uses one worker and reads a private mount. |
| Documentation | Updated README, setup, service architecture, API, schema, import, deployment, evaluation, limitations, foundation handoff and learning notes. The command in section I lists every path. |

## C. Model verification

The reviewed release is **cinematch-08-ecc3331475380f9d**. It uses 02 semantic embeddings and FAISS, 03 matrix factorization, 04 hybrid ranking, 06 optimized retrieval, 07 movie rollback and 08 personal sparse_0. The loader checks the expected 1,538,596-row mapping, 384-dimensional embeddings, 64-dimensional item factors, schema, source digests, version and policies. Readiness stays false on failure.

- The 08 manifest SHA-256 was `a062e5f2190712c2395de3151cdc3f3d6e81d5679f1fd121c36dfc0fca27e1ad`. All 16 listed payloads passed size and SHA-256 checks. All 19 local runtime source digests matched.
- Verified the upstream manifests and required payloads in `04_hybrid.zip` (1), `06_optimization.zip` (2) and `07_ranking_optimization.zip` (4). The deployment plan has no dependency on 05 or 09 at runtime.
- On 24 December, verified the original 01, 02 and 03 manifests and payloads against 08. The assembled `artifacts/final` contains 15 runtime files plus three metadata files totaling **5,523,269,195 bytes (5.14 GiB)** and a separate verified manifest, for 5,523,289,381 bytes total. All 1,538,596 canonical keys agree between 01 and 06. The 02 embedding matrix has 1,538,596 rows by 384 float32 features. The 23,352 movie factors match the exact base-CF mask, and both item and user factors have width 64.
- The CPU container rejected a smoke bundle through the deployment loader. A separate test-only engine probe loaded 36 synthetic movies. The production service never enabled smoke loading.

### Verified original exports

The supplied `results.zip`, `results (1).zip` and `results (2).zip` held 01, 02 and 03 respectively. Verified stage files were staged in `artifacts/inputs08` alongside copies of the original 04, 06, 07 and 08 ZIPs. The original downloads remain unchanged. On another machine, place the following named stage folders and later archives together under KAGGLE_INPUT_DIR. Keep the original manifest.json in each stage.

| Location under that root | Files needed |
| --- | --- |
| `01_preprocessing` | manifest.json, catalogue.parquet, base_train.parquet and preprocessing_report.json for assembly. Also movielens_id_map.parquet and tmdb_id_map.parquet for import, plus base_dev.parquet, rank_train.parquet and test.parquet for replay. Supply the full extracted folder. |
| `02_content` or `02_content.zip` | manifest.json, embeddings.npy, semantic.faiss, embedding_movie_ids.npy and tfidf.npz |
| `03_mf` or `03_mf.zip` | manifest.json and mf_factors.npz |

### Saved results and regression evidence

The reference audit read the selected Parquet rows, confirmed 2,500 unique query keys per mode, ten distinct in-range IDs per ranking and finite scores. It averaged the saved per-query metrics. The historical P95 comes from the Notebook 09 control replay.

| Route | NDCG@10 | Candidate recall | Hit rate@10 | Resident P95 | Relevant cold hits / targets |
| --- | ---: | ---: | ---: | ---: | ---: |
| Movie rollback | 0.075294 | 25.86% | 31.72% | 23.93 ms | 0 / 66,105 |
| Personal sparse_0 | 0.214135 | 17.13% | 63.04% | 23.30 ms | 0 / 33,027 |

Notebook 09 recorded identical top tens on both 2,500-query test cohorts with zero reported NDCG and candidate recall error. The experimental movie rank strategy kept all 42 retrieved relevant cold items in its validation shortlist, yet none reached the top ten. No challenger qualified. These historical results reuse previously inspected data. They cannot establish independent generalization or laptop performance.

**Local replay passed on 24 December.** All 2,500 movie and 2,500 personal queries reproduced the exact top-ten ID order. The frozen cutoffs and original test cohorts were used. Scores matched within absolute tolerance 1e-6 and relative tolerance 1e-5. Absolute NDCG@10 and candidate recall errors stayed within 1e-10. The full command took about 168 seconds including file checks and loading.

## D. Database verification

**Real Windows PostgreSQL 17.12 run, 24 December.** The first import inserted 1,538,596 movies in 380.4674 seconds. The repeat took 154.1922 seconds with all 1,538,596 unchanged, zero inserts and zero updates. Database sizes after each pass were 1,323,292,339 and 1,324,218,035 bytes. Both passes used batches of 4,000, with PostgreSQL hash joins, merge joins and JIT disabled for these importer sessions. Times include other setup activity on the laptop.

No rows were rejected, duplicated or missing. The importer omitted 8,793 ambiguous or malformed optional IMDb associations. It retained 1,538,325 TMDB links, 87,585 MovieLens links and 687,975 IMDb links. The 1,515,244 movies without base collaborative factors reinforce the importance of cold-start evaluation.

A streaming comparison matched every database canonical ID and source key to both original Parquet mappings and confirmed both fingerprints. All 1,421 distinct movie-route and 731 distinct personal-route IDs from the saved ten-item lists resolved to available movies. Full-database EXPLAIN ANALYZE used the partial canonical index for a single ID and a cursor above 1,500,000 (0.229 and 0.053 ms), and the trigram index for an Interstellar substring (26.248 ms). These are single plan samples.

After a clean PostgreSQL shutdown and restart, the count remained 1,538,596, with canonical IDs from 0 to 1,538,595 and both fingerprints unchanged. The database was stopped again and retained for local use.

The two ignored local import reports are `reports/local/08-first.json` and `reports/local/08-repeat.json`.

The earlier fixture measurements below remain available for comparison.

| Isolated synthetic database | First import | Repeat import | Database size |
| --- | ---: | ---: | ---: |
| Native PostgreSQL 17 | 36 inserted in 0.1041 s | 36 unchanged in 0.0954 s | 9,148,083 bytes |
| Compose PostgreSQL 17 | 36 inserted in 0.1608 s | 36 unchanged in 0.0669 s | 8,885,939 bytes after restart |

Both migrations applied. The new partial indexes cover available titles with pg_trgm GIN and canonical cursor scans with a B-tree. Existing unique keys protect IDs and external source pairs. The importer streams Arrow batches, checks source keys and maps, handles nulls, rejects invalid rows, omits ambiguous IMDb links and isolates conflicts. Each completed batch commits independently. An interruption test proved that verifiedRows stays zero until a successful rerun. Fixture checks resolved saved synthetic recommendations to the catalogue and covered missing and unavailable IDs. Timing samples appear in section G. Size measurements include the database itself and indexes.

## E. API and Docker verification

### 24 December full-data verification

- Started the actual CPU engine, NestJS and Vite on local loopback ports 18080, 13010 and 15173. For this test the Node launcher restricted the listening address to loopback. Both readiness probes returned 200. Model info reported the pinned version, two hashes, expected policies and 1,538,596 movies.
- Headless Chrome at a 380-pixel viewport displayed real search results, details for canonical ID 0, similar movies and the personal preview. Both POST routes returned 200 and rendered lists. The browser observed no horizontal overflow.
- A separate check compared 12 movie inputs and 12 three-event histories across warm and cold IDs. All 240 results matched on canonical ID, title, rank, strategy and score within tolerance. Empty history returned ten popularity results. Six invalid or out-of-range HTTP requests returned the expected 400, 404 or 422 responses with their request IDs.
- The local browser and test processes were stopped. No second engine was running during replay or benchmarking.

### Earlier fixture and Compose checks

- Live native services returned browse, search and canonical detail responses. Headless Chrome exercised a 380-pixel viewport, title search, details, both recommendation-unavailable states and the horizontal overflow check. No HTTP interception was used.
- Both NestJS POST routes reached FastAPI on a populated fixture database. Matching request IDs and 503 responses were observed with inference disabled. The positive payload, timeout, retry, enrichment and ordering tests used controlled dependencies. See the [API contract](api_conventions.md).
- In a temporary private WSL Ubuntu Docker environment, Compose configuration, builds, startup and rebuild passed. PostgreSQL, FastAPI, NestJS and Vite were healthy with LOAD_MODEL=false. Model info and liveness returned 200. Model readiness correctly returned 503. The frontend container reached the backend, NestJS reached ML and PostgreSQL, and all 36 rows survived a database restart. The separate CPU build imported the engine with CPU PyTorch.
- The temporary Compose stack and daemon were stopped and their isolated WSL scratch storage was removed. A persistent Docker installation was unavailable. The native run above closed the real prediction and browser checks. Docker was unavailable on the host at that time. WSL reported 7,531 MiB total and 6,772 MiB free before loading any containers. The measured native worker alone peaked at 6,959 MiB. Full-model Compose was left unverified on this configuration.

## F. Testing results

| Final suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Existing ML and notebook regressions on synthetic inputs | 35 | 0 | 0 |
| PostgreSQL constraints and importer | 14 | 0 | 0 |
| NestJS Jest | 27 | 0 | 0 |
| React Vitest | 5 | 0 | 0 |
| FastAPI Pytest | 18 | 0 | 0 |
| **Total unique automated cases** | **99** | **0** | **0** |

Prisma generation and migration, both ESLint and TypeScript checks, both production builds, Ruff lint and format checks passed. Warnings concerned Prisma configuration, Starlette's HTTPX test client and SWIG deprecations. Browser, Docker, archive and live probes are additional checks. The 99 cases are the earlier automated suite. The release preflight, 5,000-query CPU replay, one-to-one database check, benchmark, browser run and live HTTP checks on 24 December are separate from that count. The pinned CPU environment passed pip check.

## G. Performance results

Native process launch to responding probe, including polling, measured **2.465 s** for FastAPI with inference disabled, **3.576 s** for NestJS readiness and **1.717 s** for Vite. These are single launches. The following serial measurements used a 36-row fixture, a reused client and nearest-rank percentiles.

| Path | Samples | P50 ms | P95 ms | P99 ms | Operations/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native SQL title by ID | 100 | 0.1626 | 0.2966 | 0.5336 | 4,625.39 |
| Native NestJS movie details HTTP | 100 | 2.2471 | 3.5243 | 4.7961 | 396.20 |
| Compose SQL title by ID | 30 | 0.3765 | 0.8753 | 1.2877 | Unrecorded |
| Compose NestJS movie details HTTP | 30 | 4.0015 | 5.0971 | 5.7836 | Unrecorded |

### Real release on the Windows CPU

A single worker with OMP_NUM_THREADS=4, OPENBLAS_NUM_THREADS=1 and MKL_NUM_THREADS=1 loaded the reviewed bundle in **43.965 s**. FastAPI reported 45.102 s from process creation through initialization. Measured launch-to-probe times including polling were 45.54 s for FastAPI, 8.57 s for NestJS and 2.34 s for Vite. These are individual observations. Process RSS was 6,447.62 MiB at readiness and 5,246.45 MiB after the benchmark. Peak working set was 6,958.51 MiB (6.80 GiB). These numbers exclude the OS, PostgreSQL, browser and NestJS.

The first movie API call took **275.33 ms** including 211.84 ms of engine time. The first personal call took **68.46 ms** including 52.43 ms of engine time. The personal test followed the movie workload, so it shared previously loaded resources. Neither measurement includes process startup.

| Real path or timed component | P50 ms | P95 ms | P99 ms | Requests or queries/s |
| --- | ---: | ---: | ---: | ---: |
| SQL lookup | 0.18 | 0.60 | 0.75 | 3679.99 |
| NestJS details | 2.93 | 4.20 | 5.16 | 312.88 |
| Movie direct engine time | 8.03 | 33.97 | 60.86 | - |
| Movie direct FastAPI HTTP | 11.79 | 38.17 | 64.65 | 55.70 |
| Movie NestJS HTTP, one client | 17.87 | 48.62 | 49.80 | 39.07 |
| Movie engine inside NestJS request | 6.25 | 26.33 | 27.80 | - |
| Movie ML round trip excluding engine | 5.83 | 20.23 | 21.14 | - |
| Movie metadata enrichment | 1.39 | 1.79 | 2.76 | - |
| Movie NestJS HTTP, two clients | 21.83 | 61.13 | 67.30 | 66.01 |
| Personal direct engine time | 19.41 | 35.32 | 38.52 | - |
| Personal direct FastAPI HTTP | 23.47 | 38.53 | 41.12 | 41.37 |
| Personal NestJS HTTP, one client | 33.35 | 38.58 | 44.49 | 29.75 |
| Personal engine inside NestJS request | 13.89 | 20.57 | 21.27 | - |
| Personal ML round trip excluding engine | 13.10 | 15.34 | 18.17 | - |
| Personal metadata enrichment | 1.55 | 1.83 | 2.02 | - |
| Personal NestJS HTTP, two clients | 36.97 | 45.01 | 51.05 | 51.19 |

Each series used 100 calls against the full database and model. The client rotated through 12 movies with collaborative data, used three-event personal histories and requested six results. A dash indicates a nested measurement. Engine time includes any wait for the shared lock. The difference between the ML round trip and engine time includes transport, validation and serialization. Percentiles are calculated separately and cannot be added together. The benchmark measures HTTP from a local client. It excludes browser rendering and internet traffic.

Direct engine P95 was **33.97 ms movie** and **35.32 ms personal**, above the historical Kaggle values of 23.93 and 23.30 ms. The serial NestJS workload measured 26.33 and 20.57 ms inside the same engine. The small repeating preview sample, warm caches, platform and query mix differ from the historical test cohorts. The ranking replay is the like-for-like correctness check. These timings describe this laptop only. The raw measurements are in the ignored local file `reports/local/benchmark08.json`.

## H. Backend and system design

| Concept | Location | Why it is used |
| --- | --- | --- |
| Service boundaries and communication | `frontend/src/api.ts`, `backend/src/recommendations/recommendations.module.ts`, `ml-service/app/main.py` | React uses one public API. NestJS owns access to application data and calls Python over HTTP for inference. |
| Contracts, validation and errors | Nest DTOs, Zod response schema and Pydantic models | Reject malformed requests, invalid scores, duplicate results and mismatched snapshots. Correlation IDs link service logs without exposing history. |
| Dependency injection and pooling | Nest Recommendations, InferenceClient and `backend/src/database/database.module.ts` | Inject a reusable Prisma client and inference client. Share database connections and replace dependencies in isolated tests. |
| Normalization and indexes | `backend/prisma/schema.prisma` and migrations | Separate aliases and genre links from movies. Protect source namespaces, support title search and avoid sorting a full page history. |
| Ingestion and idempotence | `scripts/catalog.py` | Bounded batches limit memory. A writer lock and transactional upserts protect safe restarts. |
| Batch enrichment | Recommendations.run | Fetch metadata for the ranked IDs together and restore order from an ID map, avoiding one query per recommendation. |
| Health and lifecycle | FastAPI lifespan, `app/engine.py` and Nest health module | Load once, release the reference at shutdown and allow browsing even while ML readiness fails. |
| Memory and concurrency | `src/models/content.py`, `src/inference/engine.py`, ML Dockerfile | Map embeddings read-only, use a single worker and guard shared FAISS settings. Multiple processes would replicate resident state. |
| Networking and persistence | `docker-compose.yml` | Service DNS resolves db and ml. A named database volume survives ordinary restarts. Bind mounts keep the release out of images. |
| Configuration | Environment examples, Nest environment schema and Python Settings | Validate URLs, limits and startup flags centrally. Keep credentials out of Vite and source control. |
| Latency and throughput | `scripts/benchmark.py` and Server-Timing | Separate engine time from nested HTTP spans. Compare request rates and tail latency at controlled concurrency. |
| Integration and end-to-end checks | `scripts/check.py`, `scripts/browser-smoke.mjs` | Combine an isolated migrated database with contract tests, then exercise the actual browser and HTTP path. |

## I. Git status

Local branch `feature/phase1-inference-integration` starts at `7f0d047`. The initial integration handoff was `45b87a4`. The real-data follow-up is the documentation commit containing this version of the report. No upstream was configured. No push, merge or history rewrite was performed. Resolve the final hash with the commands below.

| Commit | Subject |
| --- | --- |
| `a3be593` | feat(ml): pin Notebook 08 and serve CPU recommendations |
| `4e3ff5b` | feat(catalog): verify snapshot imports and index title search |
| `145a030` | feat(backend): validate and enrich ranked inference responses |
| `714930d` | feat(frontend): browse the catalogue and preview recommendations |
| `c83967b` | build(docker): configure one CPU inference worker and model readiness |
| `7fdd6e2` | test(integration): check live browser flows and benchmark request latency |
| `45b87a4` | docs(phase-1): record integration results and release blockers |
| `HEAD` at verification handoff | docs(phase-1): record full catalogue and Notebook 08 CPU verification |

```powershell
git status --short --branch
git rev-parse HEAD
git log --reverse --oneline 7f0d047..HEAD
git diff --name-status 7f0d047..HEAD
git diff --check 7f0d047..HEAD
```

Expected handoff status is the branch line alone. Private archives, model bundles, generated test directories, local reports, dependencies, credentials and environment files remain excluded. No change to frozen runtime source or notebooks was required.

## J. Final verdict and independent verification

**The 24 December run verified native inference. See [final acceptance](phase1_final_acceptance.md) for the subsequent Docker results. Phase 2 requires approval.**

| Acceptance area | Status |
| --- | --- |
| Service and UI code, automated suites, documentation and disclosure of cold-start limits | Passed within the tested scope |
| NestJS to FastAPI, canonical mapping and UI | Passed with the actual release and catalogue on Windows |
| Assembly, real model readiness, full PostgreSQL import and identity checks | Passed |
| Full-data integration, browser predictions, local engine regression and loaded CPU benchmarks | Passed on the native stack |
| Compose integration | Four services, DNS, startup and persistence passed in fixture mode. The [subsequent full run](phase1_performance_benchmark.md) verified readiness and HTTP performance. |

Use PowerShell at the repository root. The [setup guide](development_setup.md) covers private .env creation, Node and Python dependencies and commands to reproduce the automated suites with a dedicated test database. A running Compose installation or native PostgreSQL 17 is required for the database. The following steps assume the example ports and credentials from your private .env. Run each command only when the preceding check has succeeded.

**1. Check the release.** The commands below use this workstation's already assembled bundle. For a new installation, follow [local CPU release](deployment_preparation.md#local-cpu-release) first. An assembly destination must be new. Stop any inference server before running replay.

```powershell
$env:KAGGLE_INPUT_DIR = "$PWD\artifacts\inputs08"
$env:ARTIFACT_DIR = "$PWD\artifacts\final"
$env:OMP_NUM_THREADS = "4"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
.\.venv\Scripts\python.exe -m scripts.release08 reference
.\.venv\Scripts\python.exe -m scripts.release08 check
.\artifacts\cpu-env\Scripts\python.exe -m scripts.release08 replay
```

**2. Reuse the local database or prepare a new one.** The verified native instance was stopped after testing. To reuse it without reimporting, run the following in PowerShell from the project root. Repeat the DATABASE_URL line in the NestJS and benchmark terminals. Keep this local file private. A new Compose database uses a different volume and needs its own import.

```powershell
$pg = "$PWD\artifacts\phase1-pg\node_modules\@embedded-postgres\windows-x64\native\bin\pg_ctl.exe"
& $pg -D "$PWD\artifacts\pg-release08\cluster" -l "$PWD\artifacts\pg-release08\db.log" -w start
$env:DATABASE_URL = (Get-Content artifacts/pg-release08/.env -Raw).Trim().Substring(13)
```

After stopping the apps, run `& $pg -D "$PWD\artifacts\pg-release08\cluster" -m fast -w stop` in that same terminal.

For a **new** database, use these commands instead. Use a fresh database or one already tied to this same snapshot. If PostgreSQL runs natively, omit the two Compose commands. The role must be able to create pg_trgm.

```powershell
docker compose config --quiet
docker compose up -d --wait db
$env:DATABASE_URL = ((Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', '')
npm.cmd --prefix backend ci
npm.cmd --prefix backend run generate
npm.cmd --prefix backend run migrate
npm.cmd --prefix backend run build
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe scripts/catalog.py "$env:KAGGLE_INPUT_DIR\01_preprocessing" --report reports/local/first.json
.\.venv\Scripts\python.exe scripts/catalog.py "$env:KAGGLE_INPUT_DIR\01_preprocessing" --report reports/local/repeat.json
```

Require complete=true, all 1,538,596 canonical IDs and a fully unchanged repeat. Keep test and development databases separate.

**3. Start a single native CPU worker.** The 16 GB Windows laptop successfully ran the full native stack. Use only one worker, stop replay first and avoid simultaneous memory-heavy workloads. Start each application from its own PowerShell terminal at the repository root. If using the retained native database, set DATABASE_URL in terminals 2 and 4 as shown in step 2.

```powershell
# Terminal 1
$env:LOAD_MODEL = "true"
$env:ARTIFACT_DIR = "$PWD\artifacts\final"
$env:OMP_NUM_THREADS = "4"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
.\artifacts\cpu-env\Scripts\python.exe -m uvicorn app.main:app --app-dir ml-service --workers 1 --host 127.0.0.1 --port 8000 --no-access-log
```
```powershell
# Terminal 2
npm.cmd --prefix backend start
```
```powershell
# Terminal 3
npm.cmd --prefix frontend run dev
```

For a full Compose trial, first stop all three native apps with Ctrl+C. Ensure the Docker VM has sufficient memory. Use a relative host path for the read-only release mount. Keep the same database volume.

```powershell
$env:LOAD_MODEL = "true"
$env:ARTIFACT_DIR = "./artifacts/final"
docker compose up --build -d --wait --wait-timeout 480
docker compose ps
```

**4. Verify either stack from another terminal.** Run the benchmark immediately after readiness, before interactive predictions. Check the generated JSON and confirm the model version, fingerprints, engine times, HTTP timings and memory. The default benchmark requires the real release. The browser test requires Chrome and a populated catalogue.

```powershell
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-RestMethod http://localhost:8000/model/info
Invoke-RestMethod http://localhost:3000/api/v1/health/ready
.\.venv\Scripts\python.exe scripts/benchmark.py --requests 100 --report reports/local/benchmark-repeat.json
node scripts/browser-smoke.mjs
```

Repeat the verification after switching to Compose with a distinct report filename. Stop native apps with Ctrl+C or use `docker compose down` for the stack. Retain the database volume. Record full-data results and seek review before any Phase 2 work.
