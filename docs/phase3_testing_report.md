# Phase 3 testing report

## Automated verification

| Subsystem | Existing | Phase 3 additions | Passed | Failed | Skipped | Blocked |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ML pipeline and notebook fixtures | 35 | 0 | 35 | 0 | 0 | 0 |
| PostgreSQL, migration and harness | 23 | 0 | 23 | 0 | 0 | 0 |
| NestJS | 49 | 5 | 54 | 0 | 0 | 0 |
| React | 5 | 9 | 14 | 0 | 0 | 0 |
| FastAPI | 20 | 0 | 20 | 0 | 0 | 0 |
| Total | 132 | 14 | 146 | 0 | 0 | 0 |

Phase 2's full suite passed post-merge. Phase 3 backend and frontend suites passed locally. The hosted Phase 3 workflow also checked the combined suites against synthetic fixtures, lint, types, Prisma validation, image builds and both dependency audits. Existing assertions remain in place. The queue test now reads the job again after the state reaches failed so it verifies the final attempts count rather than a stale object. The FastAPI and Notebook 08 model code paths are unchanged. [Hosted checks](https://github.com/nandan075/Movie_recommender/actions/workflows/phase2.yml)

## Browser and real HTTPS API

Run `node scripts/browser-phase3.mjs` against a trusted HTTPS service. For the loopback-only self-signed certificate, set UI_URL and use `--local-certificate`. The driver uses isolated Chrome profiles in artifacts. Its screenshots block the artwork CDN to exercise fallbacks. The direct API harness uses CINEMATCH_CA to validate the local certificate and CINEMATCH_EDGE_IDS=1 to verify Nginx-generated request IDs. Local credentials are disposable and are not stored by the harness.

| Workflow | Observed result |
| --- | --- |
| Home and discovery | Catalogue homepage, title autocomplete, filter submission and movie selection passed. |
| Movie detail | Real title and metadata displayed, then similar recommendations rendered. |
| Register and log in | A new account signed in using the production cookie flow. |
| Optional onboarding and profile | Saved language, genre and profile fields. Skipping preferences remains supported. |
| Rating and reviews | Persisted a rating, created a review, edited it and deleted it. |
| Favorites and watchlists | Saved a favorite, created and renamed a watchlist and added a movie. |
| Recommendations | Rendered live personalized results after stored feedback. The API also checked empty and sparse histories. |
| Logout and return | Sign-out returned 204. Re-login loaded the saved profile, favorite and watchlist. |
| Session and access | Reload restored the session. The protected account route redirected a signed-out user. |
| Layout and artwork | Inspected screenshots at 1360×900 and 390×844. Browser overflow checks passed. Posters fell back without third-party images. |

The successful browser run recorded 70 API responses. Earlier cold requests exceeded the inference deadline and were diagnosed through matching request IDs. The walkthrough checks for timeout feedback and tries one explicit UI retry. During development the browser harness was corrected to check the returned route and form value after re-login. The service persisted the profile data in both intermediate and final runs. The direct HTTPS workflow passed cache invalidation, rotation, CSRF and the unauthorized response after logout.

## Model regression

The Docker replay matched all 2,500 movie and 2,500 personal historical cases. Rank order, scores and quality metrics matched within the original tolerances. The replay ran before the online worker. The validated deployment manifest SHA-256 was 4396db0ada3465623bf4078b569750a3dc2a7b1ab0e247e7a05826235c6f7322. The full deployment reported cinematch-08-ecc3331475380f9d, 1,538,596 rows and a read-only model mount with one Python worker.

## Failure and recovery

- The live HTTPS gateway rejected invalid credentials and disallowed origins, and protected requests without a session returned 401. The secure refresh cookie, HSTS and frame embedding restrictions were verified from a client that trusted the temporary certificate. The password reset endpoint reported disabled in this production-style run.
- Existing NestJS checks covered expired tokens, refresh reuse, unauthorized collection modification, malformed inputs and the timed inference response. New tests covered upstream slot exhaustion, a 504 without a duplicate retry and an oversized upstream response.
- With Redis stopped, a movie read returned 200 and login returned 503. After restart auth returned its normal validation response. Following the Redis and NestJS restarts the worker completed a 15-job burst. Existing tests still verify queue failure and retry.
- PostgreSQL restart preserved 1,538,596 available movies. Four Phase 3 verification profiles with the saved bio remained present. Snapshot digests matched afterward. Readiness recovered after PostgreSQL and NestJS restarted.
- With FastAPI stopped, the uncached preview returned 503. After reload all six health checks passed and a real prediction returned six ranked items at the pinned version. The database, Redis, API, UI, proxy and ML containers then exited without OOM kills. Phase 1, Phase 2 and Phase 3 catalogue volumes were retained.
