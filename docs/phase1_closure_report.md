# CineMatch Phase 1 closure report

27 December 2026 · **Closed for local, CPU-only deployment**

The approved Phase 1 stack merged into [main](https://github.com/nandan075/Movie_recommender/tree/main) with its history intact. All 108 automated cases passed on merged main. Chrome and the four-service deployment passed with the full catalogue and pinned Notebook 08 bundle. No corrective code changes were necessary. Phase 2 has a branch for future work. Implementation awaits separate instructions.

## Merge record

| Order | Pull request | Head | Regular merge on main |
| --- | --- | --- | --- |
| 1 | [Foundation and ML pipeline](https://github.com/nandan075/Movie_recommender/pull/1) | 8878e7e | [779347b5412a1e9e70cd60b408d3fe87cc48f61e](https://github.com/nandan075/Movie_recommender/commit/779347b5412a1e9e70cd60b408d3fe87cc48f61e) |
| 2 | [Experimental Notebook 09](https://github.com/nandan075/Movie_recommender/pull/2) | 7f0d047 | [70f6fe81c9e4715d03c7650ee3a44ae10f4361c9](https://github.com/nandan075/Movie_recommender/commit/70f6fe81c9e4715d03c7650ee3a44ae10f4361c9) |
| 3 | [Inference integration and acceptance](https://github.com/nandan075/Movie_recommender/pull/3) | e73cfe0 | [fef7b648502974b55a4f3440adac86d028f42bd1](https://github.com/nandan075/Movie_recommender/commit/fef7b648502974b55a4f3440adac86d028f42bd1) |

The initial working tree was clean. Local and remote main started at 8eaa919. The integration tip matched the tested [e73cfe0](https://github.com/nandan075/Movie_recommender/commit/e73cfe0650a07ebb7d01ac82da580f6f7cd4e393). The cumulative diff covered 158 paths, including the earlier replacement of the legacy application. The review found no checked-in private datasets, model files, credentials or notebook outputs. The largest tracked file was the 544,885-byte Notebook 09.

GitHub showed three conflict-free PRs, no check runs or review requests, no branch protection on main, merge commits enabled and automatic branch deletion disabled. The first two drafts were marked ready. Each dependent PR was retargeted to main after its predecessor merged. The reviewed diffs contained 7 commits and 134 files, 4 commits and 11 files, then 15 commits and 50 files. GitHub confirmed all three merged. Each merge had its previous main and expected head as parents and exactly the head's file tree. All 26 development commits remain reachable.

The GitHub connector failed to change draft status. The existing repository sign-in supported the GitHub API operations. Automatic review caught a stale intermediate SHA in the initial batch command before execution. After correction, each merge ran separately with fresh checks on the remaining stack. No protection was bypassed.

## Verification on merged main

The final application merge was `fef7b648502974b55a4f3440adac86d028f42bd1`. Its Git tree `d4951e50e83fbea47fe2b86cdd25a5bfbb098f66` matched the accepted tree exactly. Local main fast-forwarded to that commit. The only subsequent tracked changes were closure documentation.

| Suite | Passed | Failed | Skipped | Blocked |
| --- | ---: | ---: | ---: | ---: |
| ML pipeline, synthetic fixture | 35 | 0 | 0 | 0 |
| PostgreSQL and catalogue | 14 | 0 | 0 | 0 |
| Acceptance harness | 8 | 0 | 0 | 0 |
| NestJS unit and integration | 27 | 0 | 0 | 0 |
| React | 5 | 0 | 0 | 0 |
| FastAPI | 19 | 0 | 0 | 0 |
| **Total** | **108** | **0** | **0** | **0** |

Test counts match the accepted baseline. The ML suite used a new temporary path and synthetic inputs. The remaining suites ran through `scripts/check.py` with the new fixture and a separate PostgreSQL 17 test container. Prisma generated the client, applied both migrations and reported an up-to-date schema. Both ESLint checks, TypeScript checks and production builds passed. Ruff passed lint and formatting across 17 files. Warnings concerned pandas concatenation, Prisma configuration and the Starlette test client. See [test setup](development_setup.md#reproduce-all-tests).

### Model, catalogue and browser

- Reused the retained Docker images and PostgreSQL volume. PostgreSQL, NestJS, FastAPI and the production React frontend all became healthy. Process inspection found one Python worker and a read-only /models mount.
- The model reported `cinematch-08-ecc3331475380f9d`, movie `rollback` and personal `sparse_0`. Notebook 09 remains experimental and inactive. The original 5.14 GiB assembled bundle, Kaggle inputs, native database and benchmark reports remain in place.
- Verified the Notebook 08 reference manifest and all 16 listed payloads by size and SHA-256. The Windows and Linux deployment manifest bytes matched the accepted SHA-256 `4396db0ada3465623bf4078b569750a3dc2a7b1ab0e247e7a05826235c6f7322`. The service also verified the pinned release at startup.
- All 1,538,596 database rows were available. Canonical IDs ran from 0 to 1,538,595. Exactly 23,352 had base collaborative factors. Two completed migrations and the verified snapshot were present. Both [snapshot fingerprints](phase1_final_acceptance.md#database-and-api), the ID range and counts survived a PostgreSQL restart.
- Chrome exercised loading, search, empty results, pagination, movie details and both previews through React, NestJS and FastAPI. Six negative request checks returned the intended status and request ID. For 12 similar and 12 personal requests, all 240 items matched direct inference and database titles, including canonical ID, order, rank, strategy, version and score tolerance.
- All 25 stored Notebook 08 functional movie examples reproduced the saved ID order and strategy. These included five examples each for TMDB-only, MovieLens-only, Indian, incomplete and cold titles. All ten empty-history popularity IDs matched the archive.
- During the deliberate database restart, two readiness requests returned 503. The PostgreSQL logs recorded administrator-initiated disconnects during restart and shutdown. All services returned to healthy, and a new prediction succeeded. No unexpected inference or startup errors were observed.
- Stopped the four application containers and isolated test database. PostgreSQL and Nginx exited 0. Uvicorn logged shutdown completion and both application servers exited 143 on SIGTERM. No OOM kills occurred. Docker images and the `cinematch_catalog` volume were retained.

## Retained acceptance evidence and limitations

The [acceptance record](phase1_final_acceptance.md) covers 2,500 movie and 2,500 personal historical queries with exact top-ten agreement. All scores were finite and within 1e-6 absolute and 1e-5 relative tolerance. NDCG@10 and candidate recall errors were at most 1e-10. Matching source, configuration, release and snapshot identities supported reusing that replay. The post-merge run used the representative checks above.

The [original performance study](phase1_performance_benchmark.md) measured 9,312 timed requests with zero errors at 1, 2, 4, 8 and 16 clients and during mixed traffic. The performance campaign was not repeated during closure.

| Acceptance measurement | Native Windows | Docker on WSL2 |
| --- | ---: | ---: |
| Model load | 57.76 s | 66.08 s |
| Similar serial P95 | 53.70 ms | 84.72 ms |
| Personal serial P95 | 48.43 ms | 86.79 ms |
| Mixed P95 | 100.65 ms | 110.51 ms |
| Mixed throughput | 62.42 req/s | 52.32 req/s |

- Docker mixed throughput was 16.2% lower. The Windows forwarding path adds latency. The one-minute workload cannot establish production-scale reliability.
- Benchmark swap occupancy reached 2,029 of 2,048 MiB, approximately 99.1%. A post-merge sample reached 2,046 MiB. Keep **one inference worker**, avoid concurrent replay or a second stack, and monitor swap traffic. After shutdown WSL reported 69 MiB swap occupied.
- The post-merge startup took 97.00 s including 90.49 s of model loading and 4.25 s of warm-up. The first six-result request returned 200 in 2.40 s against a 2.50 s deadline. Cold requests still have little margin.
- Cold-start recommendation quality remains limited. Neither selected route retrieved a relevant cold item in the held-out top ten. Successful fallback checks confirm behaviour only.

## Run the retained deployment

From PowerShell run `wsl.exe -d Ubuntu`. Keep the Ubuntu terminal open. On the verified laptop, run the following in Ubuntu.

```bash
cd /mnt/c/Users/saina/Desktop/Movie_recommender
envfile="$HOME/.config/cinematch/phase1.env"
dc() { sudo docker compose --env-file "$envfile" -p cinematch "$@"; }
sudo systemctl start docker
dc up -d --wait --wait-timeout 480
dc ps
curl -fsS http://127.0.0.1:8000/health/ready
curl -fsS http://127.0.0.1:3000/api/v1/health/ready
```

Open [CineMatch](http://localhost:5173). Use `dc stop` when finished. The [Docker runbook](phase1_docker_verification.md) covers new installations, private configuration, bundle preparation and import. Reuse the populated volume on this laptop.

## Publication and handoff

The documentation-only closure commit updates the README, foundation handoff, completion and acceptance records, and adds this report. Main permits direct documentation publication. The approved application changes arrived exclusively through PRs #1–#3.

The final main commit at closure is the [commit targeted by the annotated tag](https://github.com/nandan075/Movie_recommender/commit/v0.1.0-phase1) [v0.1.0-phase1](https://github.com/nandan075/Movie_recommender/tree/v0.1.0-phase1). It is also the starting commit of [feature/phase2-backend-development](https://github.com/nandan075/Movie_recommender/tree/feature/phase2-backend-development). The report is part of that commit, so the tag identifies its SHA without embedding a self-referential hash. The tag annotation records the full SHA. To verify the handoff, compare the local tag target to the remote peeled tag and original branch tips.

```bash
git rev-parse 'v0.1.0-phase1^{commit}'
git ls-remote origin refs/heads/main refs/heads/feature/phase2-backend-development 'refs/tags/v0.1.0-phase1^{}'
git status -sb
```

The merged branches `feature/cinematch-ml`, `feature/fullstack-phase1-foundation`, `feature/notebook09-cold-start` and `feature/phase1-inference-integration` remain available for optional later cleanup. The backup branch is retained. No release assets were uploaded. No Phase 2 implementation is included.
