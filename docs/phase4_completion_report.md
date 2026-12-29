# CineMatch Phase 4 completion report

29 December 2026. **Phase 3 is closed. Phase 4 is implemented and verified for the local production-mode demo.** The complete system runs through a loopback-only HTTPS gateway using the existing Windows and WSL2 host. The six services preserve the 1,538,596-movie catalogue, Redis and BullMQ, and the frozen Notebook 08 model. Third-party deployment cost is ₹0. Public and cloud availability remain unverified.

## Git and release management

| Reference | Verified state |
| --- | --- |
| Phase 3 | [PR #5](https://github.com/nandan075/Movie_recommender/pull/5) merged at [`3643485`](https://github.com/nandan075/Movie_recommender/commit/3643485c8dc2c5ac094c909bf9e026cc2a456c87), reviewed head `21102c4`. Owner explicitly approved that merge. |
| Closure baseline | `main` at `370c6e96949bccd20ac3f1fbad89c3f13da6ebfe`, annotated [`v0.3.0-phase3`](https://github.com/nandan075/Movie_recommender/tree/v0.3.0-phase3). Earlier Phase 1 and Phase 2 tags remain published. |
| Phase 4 release candidate | [`feature/phase4-zero-cost-deployment`](https://github.com/nandan075/Movie_recommender/tree/feature/phase4-zero-cost-deployment) targeting `main` through [draft PR #6](https://github.com/nandan075/Movie_recommender/pull/6). |
| CI | [Workflow run 52543049529](https://github.com/nandan075/Movie_recommender/actions/runs/52543049529) passed on the deployment configuration. [Checks for the draft head](https://github.com/nandan075/Movie_recommender/pull/6/checks) record verification for the final candidate. |

The commit sequence covers isolated deployment and readiness (`39ce77f`), PostgreSQL export and restore (`8c0398c`), CI and deployment checks (`e309271`), the mixed browse benchmark correction (`ca72d97`), free-tier decision (`09f62bd`), HTTPS redirect (`121d916`), deployment runbook (`acd586d`), browser error handling and final evidence. The [PR commit history](https://github.com/nandan075/Movie_recommender/pull/6/commits) records the full hashes and messages.

## Deployment and resources

| Component | Location and accessibility | Peak working memory in benchmark | Published integration |
| --- | --- | ---: | --- |
| React and Nginx static frontend | Docker inside the host web network | 10.98 MiB | Served through the local gateway. Vite output 322,928 bytes. |
| NestJS | Docker on the private app and web networks | 243.37 MiB | Same-origin `/api/v1`, pooled Prisma, one BullMQ worker slot. |
| FastAPI | Docker on the internal app network | 6,359.20 MiB | One CPU inference process, 5.14 GiB read-only private bundle. |
| PostgreSQL | Docker and dedicated local volume | 116.58 MiB | About 1.56 GB SQL data including indexes, private ingress. |
| Redis and BullMQ | Docker and dedicated local AOF volume | 19.95 MiB | Private Redis protocol, bounded cache and job records. |
| Nginx HTTPS gateway | Docker published only on loopback | 18.47 MiB | `https://localhost:8443/` with a trusted local certificate, same-origin cookies and HTTP redirect. |

The gateway and all dependencies reached ready in 156 seconds, with model process readiness at 93.22 seconds. The full [resource audit](phase4_resource_audit.md) includes per-service CPU, idle and peak memory, storage, startup, connections, cache and growth headroom. The [provider comparison](phase4_free_hosting_comparison.md) records current official limits, account conditions and costs. The indexed database exceeds the studied managed free plans. The [architecture decision](phase4_architecture_decision.md) compares distributed free cloud, hybrid, student-credit and self-hosted options. No subscription, credits, provider account or tunnel was activated. The owner supplies the existing device, electricity and network.

## Frozen model and catalogue

- Verified version `cinematch-08-ecc3331475380f9d`, movie policy `rollback`, personal policy `sparse_0`. Running image ID on both phases is `sha256:e731dd458869ee39d4730d4c043ed2d1d0e7bce900f607a35f5a31c4500e4c1e`.
- Checked raw deployment manifest SHA-256 `4396db0ada3465623bf4078b569750a3dc2a7b1ab0e247e7a05826235c6f7322`, the saved Notebook 08 reference and all required upstream and runtime checksums with the existing release verifier.
- Checked catalogue fingerprint `6e43ae89f7ab176d423da79c92c44c6b87ae0854ff55871a004c44371047ab7f` and preprocessing fingerprint `90847b4e36d41019b63679de703c24ed38854c23ef5575f8c3f920392998b68d` in PostgreSQL and the running worker.
- Git comparison against the release tag left frozen paths unchanged. Recommendation algorithms, features, weights, ranking behavior, fixtures and score tolerances stayed fixed. Notebook 09 remains experimental.
- Post-merge Phase 3 and Phase 4 each matched **2,500 movie and 2,500 personal** historical ranking cases. IDs, order, scores and metrics matched the exact retained reference under the frozen tolerances.

## Testing and builds

| Suite | Passed | Failed | Skipped | Blocked |
| --- | ---: | ---: | ---: | ---: |
| Existing ML fixtures | 35 | 0 | 0 | 0 |
| Existing PostgreSQL/upgrade tests | 23 | 0 | 0 | 0 |
| Existing NestJS | 54 | 0 | 0 | 0 |
| Existing React | 14 | 0 | 0 | 0 |
| Existing FastAPI | 20 | 0 | 0 | 0 |
| Phase 4 deployment contract | 15 | 0 | 0 | 0 |
| **Total on the candidate** | **161** | **0** | **0** | **0** |
| Historical cases after Phase 3 merge | 5,000 | 0 | 0 | 0 |
| Historical cases in Phase 4 image | 5,000 | 0 | 0 | 0 |
| Browser production-mode walkthroughs | 2 | 0 | 0 | 0 |
| Bounded HTTPS benchmark, expected statuses | 339 | 0 | 0 | 0 |

Prisma schema validation and all five migrations, Ruff, lint, types, backend and frontend production builds and Docker verification passed. Both npm audits found zero vulnerabilities. These results are separate from the Python package advisory review below. The production browser workflow covered desktop and mobile, search, profiles, rating, review, watchlist, favorite, logout and restored sessions. The browser passed 70 observed application API responses per successful walkthrough. An initial Chrome session exited during setup. The retry used the installed Chrome with an isolated profile and passed. A dedicated second walkthrough reproduced the recommendation failure state and recovered through **Try again**. Independent HTTP checks verified trusted TLS, origin rejection, asset cache headers, restricted admin access, empty/sparse/full histories, cache invalidation, refresh rotation and logout. The headless profile used a localhost-only certificate exception. Separate HTTP verification trusted the explicit CA and validated the gateway hostname. A two-account API check verified that a second user could not read the first user's private watchlist. Browser screenshots remain private. Cloud and tunnel browser tests are blocked by approval and provider setup. Cross-provider CORS and remote free-quota failure are not applicable to the local deployment.

## Performance, security and recovery

Four-client mixed traffic achieved 219.41 requests/s at 4.89 / 55.18 / 57.56 ms P50/P95/P99 and zero errors. The first similar API miss was 2.12 s and the first personalized miss was 657 ms. Warm personalized cache-hit P95 was 58.90 ms. Direct warm inference medians were 12.20 ms similar and 4.21 ms personalized. The benchmark cache hit rate was 91.07% of hit/miss responses. Windows used up to 15,331.57 MiB during startup. WSL reached 2,047.33 MiB swap under the timed workload. See the [performance report](production_performance_report.md) for all workload percentiles and their limits.

Health endpoints, request IDs, structured errors, restricted admin metrics and per-service resource sampling operated. The HTTPS edge kept FastAPI, Redis, PostgreSQL and NestJS's service port private. The validated controls include Argon2id, session rotation and revocation, secure cookies and origin checks, scoped cache, request deadlines, role/ownership tests, and isolated model mounting. Password reset mail remains disabled.

The Python OSV batch checked 42 pinned entries. It matched [PyTorch CVE-2025-3000](https://github.com/advisories/GHSA-rrmf-rvhw-rf47) and [LightGBM CVE-2026-92786](https://github.com/advisories/GHSA-fhjh-xqqj-cjf5). The advisory lists a PyTorch fix at 2.13.0 and no patched LightGBM version. The reviewed serving path uses ordinary prediction with digest-verified, read-only model inputs. The API accepts typed recommendation requests, while artifact mounts supply the sole model inputs. The observed serving requests used ordinary rank prediction. The frozen pins were preserved. Include both advisories in the exposure review before a public release.

Redis recovered with AOF data intact while the catalogue remained reachable and authentication failed closed. PostgreSQL loss affected API readiness and it recovered after restart. NestJS restarted successfully. With the model paused, the gateway returned a bounded HTTP 504 in 7.03 seconds. The stopped model yielded a 503, then recovered in 139 seconds and returned eight real recommendations. BullMQ processed, deduplicated and retried synthetic jobs. A private Docker network interruption returned HTTP 503 and recovered after reconnecting the same FastAPI process. The catalogue-only archive and the full 210,517,022-byte archive restored successfully. The full restore rejected a damaged copy, then verified both fingerprints, five migrations and zero invalid indexes on the isolated target. Switching to the previous frontend image and back preserved SPA access, API health and the service volumes. [Recovery record](backup_and_recovery.md)

## Acceptance checklist

| # | Criterion | Status | Verification |
| ---: | --- | --- | --- |
| 1 | Phase 3 PR #5 merged | PASS | `3643485` on `main`. |
| 2 | Phase 3 tag created and verified | PASS | Remote annotated `v0.3.0-phase3` peels to `370c6e9`. |
| 3 | Phase 3 closure report completed | PASS | [Closure report](phase3_closure_report.md). |
| 4 | Phase 4 branch created from closure baseline | PASS | Closure tag is the branch base. |
| 5 | Actual resource requirements measured | PASS | [Per-service audit](phase4_resource_audit.md). |
| 6 | Current free offerings verified | PASS | [Official provider references](phase4_free_hosting_comparison.md). |
| 7 | Zero-cost architecture selected | PASS | [Decision](phase4_architecture_decision.md). |
| 8 | No paid infrastructure activated | PASS | Existing local host only. |
| 9 | Frozen Notebook 08 model unchanged | PASS | Frozen Git paths and matching CPU image. |
| 10 | Model artifact checksums verified | PASS | Approved manifest, exact payloads and upstream checks. |
| 11 | All 5,000 historical cases matched | PASS | Both cohorts passed in both replays. |
| 12 | All 146 existing tests passed | PASS | Existing five suites. |
| 13 | New Phase 4 tests passed | PASS | 15 automated tests and deployed workflow checks. |
| 14 | Complete database retained | PASS | 1,538,596 available movies. |
| 15 | Both catalogue fingerprints verified | PASS | SQL snapshot, real worker and replay. |
| 16 | Frontend deployment verified | PASS | Same-origin Vite, SPA routing, asset headers and browsers. |
| 17 | NestJS deployment verified | PASS | Prisma, auth, readiness, timed traffic and restart. |
| 18 | FastAPI and frozen model deployment verified | PASS | Read-only model and real prediction on CPU. |
| 19 | Redis and BullMQ preserved | PASS | Cache hit, isolation, invalidation, TTL, AOF and job checks. |
| 20 | Secure service communication verified | PASS | TLS edge and private Compose network within the selected single host. |
| 21 | Authentication and authorization verified | PASS | Browser, fixtures and direct HTTP. |
| 22 | HTTPS configuration verified | PASS | Explicit CA, localhost hostname, HTTP redirect and security headers. |
| 23 | Browser end-to-end tests completed | PASS | Real local app with desktop, mobile and retry. |
| 24 | Monitoring and logging operational | PASS | Health, request correlation, diagnosis and resource samples. |
| 25 | Cold-start and warm-up measured | PASS | Ready 156 s, model 93.22 s and first-miss timings. |
| 26 | Performance and resource report completed | PASS | 339 requests and per-service measurements. |
| 27 | Backup and recovery verified | PASS | Catalogue restore, full archive restore and service interruption tests. |
| 28 | Deployment rollback documented and validated | PASS | Previous frontend image and return to accepted release through HTTPS. |
| 29 | CI workflows passed | PASS | App and Docker jobs, [PR checks](https://github.com/nandan075/Movie_recommender/pull/6/checks). |
| 30 | Deployment automation prepared | PASS | Reproducible Compose launcher and CI with an operator launch gate. |
| 31 | Public demo URL verified | BLOCKED | Needs authorized publishing, data-rights confirmation, advisory review and an approved access setup. |
| 32 | Actual hosting cost and limits documented | PASS | ₹0 third-party charges, local hardware and uptime limits recorded. |
| 33 | Final architecture documented | PASS | [Production architecture](production_architecture.md). |
| 34 | Phase 4 PR published | PASS | [Draft PR #6](https://github.com/nandan075/Movie_recommender/pull/6). |
| 35 | Final engineering report completed | PASS | [Project report](project_final_report.md) and this acceptance record. |

## Final state and owner review

**34 PASS, 0 FAIL, 1 BLOCKED, 0 NOT APPLICABLE.** The tested scope is a production-mode local demo suitable for a supervised placement walkthrough. A publicly reachable cloud release and related multi-host controls remain outside the deployed scope. Start a private demo using the [production runbook](production_runbook.md). The local stack may be stopped between demonstrations to release host memory, with its volumes preserved.

For an external session, the owner needs to approve the audience, the time window and a specific no-billing gateway after reviewing the two package advisories and the dataset and artwork conditions. Then configure the restricted gateway, validate the external browser and remove the route at the end. The [recording procedure](production_runbook.md#controlled-remote-window) is available while access is pending. Future optional work includes sizing a funded or institutional host, approved dependency updates with a full model replay, email delivery and new cold-item evaluation. The draft PR awaits review.
