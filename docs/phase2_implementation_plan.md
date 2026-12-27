# Phase 2 implementation plan

Started clean on 27 December 2026. Local and remote main, feature/phase2-backend-development and v0.1.0-phase1 all resolved to 6811e2cf717e4817d69bde965ca0c66dade7c57b. Development stays on the feature branch. The [closure evidence](phase1_closure_report.md) and [hardware limits](phase1_performance_benchmark.md) are the regression baseline.

## Work and verification checklist

1. Audit the tag, PR history, working tree, Docker and current API. Retain the versioned NestJS entry point, shared Prisma pool, strict DTOs, HTTP correlation, catalogue snapshot checks and one Python worker.
2. Extend the existing account, rating, review and session models. Preserve legacy watchlist items. Check clean migration, upgrade, constraints and query plans.
3. Add password hashing, short access tokens, rotating refresh families, CSRF controls, reset adapter and guards. Test expiry, replay, races and role isolation.
4. Add private profiles, settings, session management and preferences. Test deactivation and ownership.
5. Extend bounded catalogue filters and sorting. Retain Phase 1 pagination and literal search.
6. Add transactional ratings, separate aggregates, paged reviews and negative cases.
7. Implement named watchlists and favorites. Test visibility, duplicate writes and cross-account mutations.
8. Record controlled interaction events with idempotency. Keep weak signals out of the ranking payload.
9. Adapt stored explicit histories and cold preferences to Notebook 08. Check the HTTP boundary, order and fallback.
10. Introduce cache-aside, versioned keys, bounded TTLs, coalescing and Redis limits. Test expiration, invalidation, isolation and outages.
11. Add bounded BullMQ maintenance with retry, deduplication and administration. Test worker failure and recovery.
12. Harden configuration, headers, private service access and observability. Check dependencies and failure paths.
13. Extend the current React view with protected account controls. Test the complete browser journey.
14. Extend Compose, resource limits and CI. Validate builds and local deployment.
15. Run the prior suites plus new tests. Check dependency restarts and real model responses separately.
16. Measure endpoint distributions, cache behaviour, job performance, SQL plans and host pressure. Avoid simultaneous full model processes.
17. Record results, risks and runbooks, scan the diff, push the feature branch and open a draft PR. No merge, release or Phase 3 work.

See the completion report for actual outcomes. A checklist entry alone does not certify completion.
