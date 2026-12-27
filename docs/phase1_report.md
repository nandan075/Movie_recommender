# CineMatch Phase 1 handoff

This is the historical foundation handoff. See the [current integration report](phase1_completion_report.md) for the subsequent Docker, API and release checks.

**Local foundation implemented and verified with fixtures. Docker runtime and full-data verification remain open.** No authentication or later product endpoints were added.

## Repository and implementation

Started from feature/cinematch-ml at 2b3b965. The new branch is feature/fullstack-phase1-foundation. Origin remains the existing GitHub repository. The local commits include 72a727c preserving the previously uncommitted ML work, 37f838a for database, importer and API, and fc84c6c for the frontend, ML service and development infrastructure. No push, reset or merge was performed. Artifacts stay ignored. See the branch log for the documentation commit.

| Area | Files and decisions |
| --- | --- |
| Main API | backend/src with config, HTTP conventions, health, database and movies modules. NestJS 11.2.14 and TypeScript 5.9.3. |
| Database | backend/prisma/schema.prisma, migration 202612210001_foundation and repeatable genre seed. Prisma 6.19.3 and PostgreSQL 17.12. |
| Offline integration | scripts/catalog.py, test_database.py, plans.py, health.py and check.py. PyArrow 23.0.1 and psycopg 3.3.10. |
| ML boundary | ml-service/app, tests, requirements.in and pinned requirements.txt. FastAPI 0.168.3, Pydantic 2.13.5 and Uvicorn 0.58.0. |
| Browser | frontend/src with HTTP client, preview, tests and CSS. React 19.3.1, React Router 7.18.8, Tailwind 4.3.5 and Vite 7.3.8. |
| Infrastructure | Dockerfiles, root docker-compose.yml, infrastructure/compose.test.yml, example environments, ignore files and lint configs. Node 22.23.2 and npm lockfiles. The frontend lock generated with npm 11 also installed cleanly with npm 10.9.8. |

The [architecture](fullstack_architecture.md) explains the modular monolith and Python boundary. The [ER diagram](database_schema.md) covers all 16 tables and deletion behavior. Prisma validation, client generation, deployment to an empty isolated cluster, a second deployment and status succeeded. Prisma reported no schema differences. The seed inserted three genres. SQL checks were exercised separately.

## Import and mapping

The real Notebook 01 export was absent. The existing synthetic Notebook 01 and 08 outputs share a preprocessing fingerprint. Four batches of nine processed all 36 valid source rows with 36 canonical matches, no duplicate or rejected rows and no missing canonical IDs. There were 25 TMDB, 30 MovieLens and 25 IMDb mappings, 36 movies with genres, 36 genre links, 25 known languages, 21 Indian films, six TMDB-only movies and eight without base factors. Eleven rows lacked original title, release date, year and known language. Twelve lacked overview. Runtime, posters and aggregate ratings were absent from the source schema.

| Run | Inserted | Updated | Unchanged | Seconds |
| --- | ---: | ---: | ---: | ---: |
| [First](import-first.json) | 36 | 0 | 0 | 0.1314 |
| [Repeat](import-repeat.json) | 0 | 0 | 36 | 0.1140 |

All 17 distinct movie-mode IDs and all 35 distinct personal-mode IDs from the synthetic 08 records resolved. See [resolution report](fixture_resolution.json) and [import workflow](catalog_import.md). A deliberate external-ID collision rolled back. Normal unavailable-item resolution omitted the unavailable movie and reported the unresolved ID.

PostgreSQL chose sequential scans for canonical and external lookup, plus a top-N heapsort for the first page. Recorded execution times were 0.026, 0.018 and 0.050 ms respectively. These tiny-table [execution plans](query_plans.md) are not capacity estimates.

## Checks

| Suite | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| NestJS configuration and Supertest HTTP checks, Jest 29.7.0 | 15 | 0 | 0 |
| PostgreSQL and importer integration | 13 | 0 | 0 |
| FastAPI Pytest | 4 | 0 | 0 |
| React Vitest | 3 | 0 | 0 |
| Existing ML workflows, Pytest | 24 | 0 | 0 |
| Total | 59 | 0 | 0 |

Both TypeScript projects passed ESLint, type checking and builds. Prettier ran. Phase 1 Python passed Ruff lint and format checks. The service tests ran under Python 3.14.6 and the ML suite under 3.13.14. The combined Linux Python 3.13 dependency set resolved without touching ML requirements. The optional model image was not built. Warnings include the Prisma 6 seed configuration deprecation, the Starlette HTTPX test-client transition and FAISS SWIG deprecations.

A native headless Chrome run displayed six fixture rows fetched from NestJS and PostgreSQL, reloaded after refresh and had no horizontal overflow at 380 px. The NestJS readiness probe and OpenAPI JSON returned 200. FastAPI live and model info returned 200. Readiness returned 503 pending as designed. A native database restart retained 36 movies. Temporary services were stopped. Compose YAML parsed, but Docker was unavailable. Images, container networking, health sequencing, named-volume persistence and container shutdown still require a real Docker run.

## Acceptance checklist

| # | Criterion | Evidence or outstanding check |
| --- | --- | --- |
| 1 | Preserve ML | Verified by baseline snapshot and regression suite |
| 2 | Structure | Implemented in the existing repository |
| 3 | NestJS startup | Passed locally |
| 4 | PostgreSQL and Prisma | Passed with native isolated PostgreSQL |
| 5 | Schema | 16 tables migrated |
| 6 | Migration | Applied and checked for drift |
| 7 | Import | Fixture passed. Full dataset pending |
| 8 | IDs | Fixture passed. Full snapshot and model pairing pending |
| 9 | Backend APIs | HTTP and browser tests passed |
| 10 | FastAPI | Foundation passed. Model pending |
| 11 | React | Build and browser preview passed |
| 12 | Docker | Configuration implemented. Runtime unverified |
| 13 | Environment and dependencies | Examples, lockfiles and local installs verified. Image builds pending |
| 14 | Tests | Available suites passed. No Docker tests executed |
| 15 | Documentation | Setup, schema, import, API, learning notes and report provided |
| 16 | Previous artifacts | Preserved. No previous archive replaced |

Use [development setup](development_setup.md) for exact Windows commands, including isolated checks and persistence verification. See [API conventions](api_conventions.md) and [placement learning notes](phase1_learning_notes.md).

## Remaining work

Obtain and verify the full 01 preprocessing folder, run two imports in a separate empty database and review conflicts and full-size query plans. Obtain the full 08 validation archive and assemble a reviewed release before enabling model loading. No production recommendation endpoints exist. Docker verification requires Docker Desktop or another Compose v2 environment. Phase 2 authentication, session policy and account verification decisions await review. No known failing local tests remain.
