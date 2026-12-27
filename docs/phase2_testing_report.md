# Phase 2 testing report

The 35 original synthetic ML tests, 23 PostgreSQL and harness cases, 49 NestJS cases, five React tests and 20 FastAPI cases passed locally. The total was 132 passed, zero failed, zero skipped and zero blocked in the final local suite. Python and JavaScript lint, type checks, builds and Prisma generation passed. The Prisma migration applied in PostgreSQL 17 on a fresh database and preserved a populated legacy watchlist in the upgrade fixture. Existing Phase 1 test assertions were retained.

The full CPU replay in Docker compared 2,500 movie and 2,500 personal queries to the saved Notebook 08 rankings and metrics. Both cohorts matched exact order and agreed within the existing score and metric tolerances. This rerun is separate from the 132 suite cases. The tested build used unchanged engine source and payloads with the new FastAPI onboarding adapter.

Security tests cover public role assignment, credential validation, CSRF, token expiration, rotation, concurrent reuse, password reset, deactivation, owner scoping, Redis failure and rate budgets. Cache tests cover isolation, expiry, coalescing and history-version invalidation. BullMQ tests cover real worker execution, failure retries and recovery. Dependency audits returned zero advisories after scoped Prisma dependency overrides. Deprecation warnings remain for underlying tools, so advisory and compatibility checks remain part of CI.

The first hosted test run exposed an undeclared IPython dependency in the existing notebook fixtures. The dependency is now declared in requirements.txt. No notebook tests were changed.

Local Compose smoke passed with all five services and the migrated catalogue copy. Verified direct HTTP workflows and Chrome, a missing artifact in the built ML image, Redis outage and reconnect, PostgreSQL restart and a model-worker reload. The readiness gate and error codes matched expectations. Two driver defects were fixed during verification. Search now targets the catalogue form and Chrome predicates return booleans.

See the [completion report](phase2_completion_report.md) for the real-deployment and GitHub workflow results.
