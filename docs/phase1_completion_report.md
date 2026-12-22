# CineMatch Phase 1 completion report

**22 December 2026 · Acceptance blocked · Phase 2 on hold**

The integration code and development checks are complete. Three missing original exports prevent acceptance with the approved model and catalogue. No model was retrained. No Notebook 09 challenger, substitute production model or new notebook was introduced.

## A. Initial repository audit

The clean starting branch was `feature/notebook09-cold-start` at `7f0d047b9bb695bbff58220204c69fe0f38c9f0d`, matching its local tracking reference. Origin was `https://github.com/nandan075/Movie_recommender`. There were no staged, unstaged or untracked changes. The existing ML and foundation branches ended at `2b3b965` and `8878e7e`.

The repository already contained notebooks 01–09, Python ranking and assembly code, a Prisma schema, an importer, health probes, a NestJS preview, a React shell, Compose definitions and tests. The [historical handoff](phase1_report.md) covered the foundation. The current Phase 1 scope adds search, details, inference, enrichment, deployment checks and performance evidence. No separate roadmap file was found. The prior architecture described the recommendation call as future work.

The gaps were a release-specific validation path, both HTTP prediction contracts, catalogue completion checks, browser integration, live Docker evidence, latency instrumentation and full-data verification. The audit found the reviewed archives from 04 through 09. Searches of the project, local downloads, likely user data directories and caches found only small test inputs for the earlier stages.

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
- The plan specifies 15 runtime files and three metadata files totaling **5,523,269,195 bytes (5.14 GiB)** before manifest overhead. Reconstructing the expected manifest from the reviewed plan matched the deployment pin. This is a projected payload size. The full directory, its final disk usage and successful loading remain unverified.
- The CPU container rejected a smoke bundle through the deployment loader. A separate test-only engine probe loaded 36 synthetic movies. The production service never enabled smoke loading.

### Required original exports

Place the original saved outputs paired with 08 under `C:\Users\saina\Downloads` alongside 04, 06, 07 and `08_final_models.zip`. Alternatively use one root specified by KAGGLE_INPUT_DIR. Preserve filenames, bytes and the original manifest.json in each stage. Download the saved Kaggle output folders, including the files visible outside any stage ZIP. A resume checkpoint alone cannot be used.

| Missing location under that root | Files needed |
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

Local engine replay remains blocked. The replay utility requires exact ID order, score absolute tolerance 1e-6 and relative tolerance 1e-5, and NDCG@10 and candidate recall absolute errors at most 1e-10. It uses the frozen historical cohorts and cutoffs.

## D. Database verification

Real rows imported in this run **none**. The target is 1,538,596 canonical rows. Full duration, disk use, plans, missing IDs and cross-service identity remain open.

| Isolated synthetic database | First import | Repeat import | Database size |
| --- | ---: | ---: | ---: |
| Native PostgreSQL 17 | 36 inserted in 0.1041 s | 36 unchanged in 0.0954 s | 9,148,083 bytes |
| Compose PostgreSQL 17 | 36 inserted in 0.1608 s | 36 unchanged in 0.0669 s | 8,885,939 bytes after restart |

Both migrations applied. The new partial indexes cover available titles with pg_trgm GIN and canonical cursor scans with a B-tree. Existing unique keys protect IDs and external source pairs. The importer streams Arrow batches, checks source keys and maps, handles nulls, rejects invalid rows, omits ambiguous IMDb links and isolates conflicts. Each completed batch commits independently. An interruption test proved that verifiedRows stays zero until a successful rerun. Fixture checks resolved saved synthetic recommendations to the catalogue and covered missing and unavailable IDs. Timing samples appear in section G. Size measurements include the database itself and indexes.

## E. API and Docker verification

- Live native services returned browse, search and canonical detail responses. Headless Chrome exercised a 380-pixel viewport, title search, details, both recommendation-unavailable states and the horizontal overflow check. No HTTP interception was used.
- Both NestJS POST routes reached FastAPI on a populated fixture database. Matching request IDs and 503 responses were observed with inference disabled. The positive payload, timeout, retry, enrichment and ordering tests used controlled dependencies. See the [API contract](api_conventions.md).
- In a temporary private WSL Ubuntu Docker environment, Compose configuration, builds, startup and rebuild passed. PostgreSQL, FastAPI, NestJS and Vite were healthy with LOAD_MODEL=false. Model info and liveness returned 200. Model readiness correctly returned 503. The frontend container reached the backend, NestJS reached ML and PostgreSQL, and all 36 rows survived a database restart. The separate CPU build imported the engine with CPU PyTorch.
- The temporary Compose stack and daemon were stopped and their isolated WSL scratch storage was removed. A persistent Docker installation was unavailable. Full-model container readiness, real successful predictions and a complete real browser round trip remain open.

## F. Testing results

| Final suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Existing ML and notebook regressions on synthetic inputs | 35 | 0 | 0 |
| PostgreSQL constraints and importer | 14 | 0 | 0 |
| NestJS Jest | 27 | 0 | 0 |
| React Vitest | 5 | 0 | 0 |
| FastAPI Pytest | 18 | 0 | 0 |
| **Total unique automated cases** | **99** | **0** | **0** |

Prisma generation and migration, both ESLint and TypeScript checks, both production builds, Ruff lint and format checks passed. Warnings concerned Prisma configuration, Starlette's HTTPX test client and SWIG deprecations. Browser, Docker, archive and live probes are additional checks. The missing-input preflight exits unsuccessfully as designed. Real-data checks were never run and are outside the test count.

## G. Performance results

Native process launch to responding probe, including polling, measured **2.465 s** for FastAPI with inference disabled, **3.576 s** for NestJS readiness and **1.717 s** for Vite. These are single launches. The following serial measurements used a 36-row fixture, a reused client and nearest-rank percentiles.

| Path | Samples | P50 ms | P95 ms | P99 ms | Operations/s |
| --- | ---: | ---: | ---: | ---: | ---: |
| Native SQL title by ID | 100 | 0.1626 | 0.2966 | 0.5336 | 4,625.39 |
| Native NestJS movie details HTTP | 100 | 2.2471 | 3.5243 | 4.7961 | 396.20 |
| Compose SQL title by ID | 30 | 0.3765 | 0.8753 | 1.2877 | Unrecorded |
| Compose NestJS movie details HTTP | 30 | 4.0015 | 5.0971 | 5.7836 | Unrecorded |

Full-scale model load time, resident and peak RAM, first and warm predictions, serial and two-client throughput, inter-service overhead and end-to-end recommendation percentiles are **unmeasured**. No comparison with historical inference speed is justified yet. The benchmark records one first call per mode, direct FastAPI HTTP and engine time, then serial and two-client NestJS timings. The first mode can warm shared resources for the second. Engine timing includes lock wait. Subtracting inference from the ML round trip estimates transport, validation and serialization together. It does not isolate network latency. Memory fields measure the ML process only.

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

Local branch `feature/phase1-inference-integration` starts at `7f0d047`. No upstream was configured. No push, merge or history rewrite was requested for this work. The final documentation commit contains this file. Resolve its hash with the commands below.

| Commit | Subject |
| --- | --- |
| `a3be593` | feat(ml): pin Notebook 08 and serve CPU recommendations |
| `4e3ff5b` | feat(catalog): verify snapshot imports and index title search |
| `145a030` | feat(backend): validate and enrich ranked inference responses |
| `714930d` | feat(frontend): browse the catalogue and preview recommendations |
| `c83967b` | build(docker): configure one CPU inference worker and model readiness |
| `7fdd6e2` | test(integration): check live browser flows and benchmark request latency |
| `HEAD` at handoff | docs(phase-1): record integration results and release blockers |

```powershell
git status --short --branch
git rev-parse HEAD
git log --reverse --oneline 7f0d047..HEAD
git diff --name-status 7f0d047..HEAD
git diff --check 7f0d047..HEAD
```

Expected handoff status is the branch line alone. Private archives, model bundles, generated test directories, local reports, dependencies, credentials and environment files remain excluded. No change to frozen runtime source or notebooks was required.

## J. Final verdict and independent verification

**Phase 1 is open. Phase 2 is neither approved nor started.**

| Acceptance area | Status |
| --- | --- |
| Service and UI code, automated suites, documentation and disclosure of cold-start limits | Passed within the tested scope |
| NestJS to FastAPI, Compose, canonical mapping and UI | Partial. Fixture, process and unavailable paths verified. Real success paths remain open. |
| Assembly, real model readiness, full PostgreSQL import and identity checks | Blocked on 01, 02 and 03 |
| Full-data integration, browser predictions, local engine regression and loaded CPU benchmarks | Awaiting the release and catalogue |

Use PowerShell at the repository root. The [setup guide](development_setup.md) covers private .env creation, Node and Python dependencies and commands to reproduce the automated suites with a dedicated test database. A running Compose installation or native PostgreSQL 17 is required for the database. The following steps assume the example ports and credentials from your private .env. Run each command only when the preceding check has succeeded.

**1. Check the available archive and then the complete inputs.** The second command currently reports the missing stages. After supplying them, follow [local CPU release](deployment_preparation.md#local-cpu-release) to install the pinned runtime, assemble into a fresh release-08 directory and replay both cohorts before starting any inference server.

```powershell
.\.venv\Scripts\python.exe -m scripts.release08 reference
.\.venv\Scripts\python.exe -m scripts.release08 check
```

**2. Prepare the development database and import twice.** Use a fresh database or one already tied to this same snapshot. If PostgreSQL runs natively, omit the two Compose commands. The role must be able to create pg_trgm.

```powershell
docker compose config --quiet
docker compose up -d --wait db
$env:DATABASE_URL = ((Get-Content .env | Where-Object { $_ -match '^DATABASE_URL=' }) -replace '^DATABASE_URL=', '')
npm.cmd --prefix backend ci
npm.cmd --prefix backend run generate
npm.cmd --prefix backend run migrate
npm.cmd --prefix backend run build
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe scripts/catalog.py "$HOME\Downloads\01_preprocessing" --report reports/local/first.json
.\.venv\Scripts\python.exe scripts/catalog.py "$HOME\Downloads\01_preprocessing" --report reports/local/repeat.json
```

Require complete=true, all 1,538,596 canonical IDs and a fully unchanged repeat. Keep test and development databases separate.

**3. Start a single native CPU worker.** On this 16 GB machine the isolated WSL environment had about 7.4 GiB available. A full bundle can require much more memory than its disk size. Prefer native Python with only PostgreSQL in Docker. Close heavy workloads first. Stop on memory pressure. Do not run a second engine during replay. Use three terminals in the repository root.

```powershell
# Terminal 1
$env:LOAD_MODEL = "true"
$env:ARTIFACT_DIR = "$PWD\artifacts\release-08"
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
$env:ARTIFACT_DIR = "./artifacts/release-08"
docker compose up --build -d --wait --wait-timeout 360
docker compose ps
```

**4. Verify either stack from another terminal.** Run the benchmark immediately after readiness, before interactive predictions. Check the generated JSON and confirm the model version, fingerprints, engine times, HTTP timings and memory. The default benchmark requires the real release. The browser test requires Chrome and a populated catalogue.

```powershell
Invoke-RestMethod http://localhost:8000/health/ready
Invoke-RestMethod http://localhost:8000/model/info
Invoke-RestMethod http://localhost:3000/api/v1/health/ready
.\.venv\Scripts\python.exe scripts/benchmark.py --requests 100 --report reports/local/benchmark.json
node scripts/browser-smoke.mjs
```

Repeat the verification after switching to Compose with a distinct report filename. Stop native apps with Ctrl+C or use `docker compose down` for the stack. Retain the database volume. Record full-data results and seek review before any Phase 2 work.
