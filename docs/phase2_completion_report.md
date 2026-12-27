# Phase 2 completion report

The Phase 2 backend adds session-bound accounts, user-owned collections, explicit feedback, personalized ranking, Redis and bounded maintenance jobs. The feature branch started clean at the Phase 1 tag commit 6811e2cf717e4817d69bde965ca0c66dade7c57b. Review the changes on feature/phase2-backend-development. List the milestone commits with `git log --oneline v0.1.0-phase1..feature/phase2-backend-development`.

## Verification

| Component | Implemented | Evidence |
| --- | --- | --- |
| Authentication and users | Register, login, rotation, reuse detection, revocation, password change, reset, profile and preferences | NestJS tests and real API workflow |
| Catalogue and database | Filters, cursors, popular and newest sort, suggestions, five migrations | Fresh and populated fixtures, migrated full copy, two indexed query plans |
| Ratings and reviews | Owner-scoped writes, paginated lists, separate user rating aggregate | PostgreSQL constraints, duplicate and ownership tests, browser |
| Collections and activity | Private and shared watchlists, favorites, consented events | Jest and UI smoke, transactional event version increments |
| Recommendations | Authenticated ratings, explicit onboarding, ordered enrichment, original anonymous previews | 5,000 historical queries, 20 HTTP contract cases in FastAPI, full-model API and Chrome |
| Cache and rate limits | Atomic Redis budgets, history version, model and snapshot keys, bounded TTL, fallback | Expiry, isolation, concurrency, invalidation and live restart checks |
| Jobs | Periodic expiry cleanup, retries, failed-job inspection and retry | Real Redis worker failure recovery and a 15-job burst |
| Operations | Helmet, explicit CORS, body limit, request IDs, database and queue metrics | Security tests, dependency audit and local Compose |
| Frontend | Account, rating and review, preferences, collections and recommendation flows | Chrome and five React cases |

All 132 automated tests passed. No cases failed, skipped or remained blocked after the final local run. All 108 Phase 1 tests are included in that count. Lint, type checks, Prisma generation, migrations and production builds passed. See the [test accounting](phase2_testing_report.md).

The five Docker services ran with the verified production release, 1,538,596 movies and one FastAPI process. The copied PostgreSQL catalogue kept both original fingerprints. Offline replay returned 2,500 exact movie rankings and 2,500 exact personalized rankings with score and metric agreement. Notebook 08 remains pinned at cinematch-08-ecc3331475380f9d. Notebook 09 stays experimental.

Chrome verified the preserved catalogue and both anonymous recommendation lists, then completed registration, sign-in, preferences, rating, review, favorites, watchlist, member recommendations and sign-out. A separate HTTP workflow validated empty, sparse and longer histories, token rotation, logout and unauthorized access.

During live Redis downtime, catalogue reads returned 200 and auth returned 503. Auth returned to normal validation after Redis restarted. PostgreSQL restart retained the full row count, both fingerprints and migration state. The uncached preview returned 503 while the ML service was stopped. The same pinned worker reached readiness after restart.

## Engineering decisions

The account and rating work reuses the Phase 1 PostgreSQL model and its shared Prisma connection pool. Reading a user history version gives cache invalidation the same transaction boundary as the state change. The scheduler uses Redis and can recover periodic maintenance independently of writes. Ranking uses recorded explicit ratings and existing onboarding signals. The service neither fabricates ratings nor creates embeddings for new user accounts.

Redis stays on a private network with a 64 MiB data limit. The original Phase 1 database and model are preserved. The operational workflow uses a private clone for Phase 2 test writes. Production users require a configured production email adapter before password reset can be enabled. Cold-start relevance, longer load tests and cloud deployment remain follow-up work. The one-module repository with a single inference worker and a small maintenance worker is suitable for paired local development and limited demos under measured conditions.

The authenticated API benchmark ran 198 requests with zero errors. Forty repeated member predictions reached 71.17 ms P95 with all responses served from cache. WSL peaked at its full 2 GiB swap allocation during build and model overlap. This host has limited headroom for concurrent development workloads. See the [performance study](phase2_performance_benchmark.md) for methods, percentiles and caveats.

## Publication gates

The local workflow validated database setup, tests, lint and builds. The Compose production overlay passed configuration validation. The GitHub Actions workflow includes synthetic tests and Docker builds. View hosted runs for the same branch and commit on [GitHub Actions](https://github.com/nandan075/Movie_recommender/actions/workflows/phase2.yml).

Review the [migration and rollback guide](phase2_database_design.md) before applying migrations to a live database. Future deployment instructions cover private images and model verification. Phase 2 is submitted as a draft for review. Phase 1 refs are preserved and no Phase 3 implementation is included.
