# CineMatch Phase 3 closure

29 December 2026. Phase 3 closed after the frontend and production-readiness branch passed review and post-merge verification.

| Release reference | Value |
| --- | --- |
| Pull request | [#5](https://github.com/nandan075/Movie_recommender/pull/5) |
| Reviewed head | `21102c4bf4ea6145973694e6032f0b0b43e9b38c` |
| Base at merge | `714c5aa095bd5d636c76cdea8168dfdb6c5501de` |
| Merge | [`3643485c8dc2c5ac094c909bf9e026cc2a456c87`](https://github.com/nandan075/Movie_recommender/commit/3643485c8dc2c5ac094c909bf9e026cc2a456c87) |
| Release | [`v0.3.0-phase3`](https://github.com/nandan075/Movie_recommender/tree/v0.3.0-phase3) |

PR #5 was mergeable with all four GitHub checks green. The owner explicitly cleared the Phase 3 merge after automatic approval review initially blocked the action at the review gate. The merge tree matched the reviewed head, and local `main` fast-forwarded to the merge. Phase 1 and Phase 2 remain available at `v0.1.0-phase1` and `v0.2.0-phase2`. Phase 2 PR #4 merged at `f3508b171f5942c62d229704588745fcd090fd70`.

## Post-merge verification

| Verification | Result |
| --- | --- |
| [Phase 3 acceptance](phase3_completion_report.md) | 30/30 |
| Hosted checks | [Run 52515967839](https://github.com/nandan075/Movie_recommender/actions/runs/52515967839) and [run 52516138709](https://github.com/nandan075/Movie_recommender/actions/runs/52516138709) succeeded. |
| Automated tests | 146 passed. 35 pipeline, 23 database and upgrade, 54 NestJS, 14 React and 20 FastAPI. Zero failures or skips. Pandas and Python each emitted one test warning. |
| Toolchain | Prisma validation and migrations, lint, type checks, Vite and Nest builds, Ruff lint and format checks succeeded. Both npm audits reported zero vulnerabilities. |
| Catalogue | 1,538,596 available movies. Verified catalogue `6e43ae89f7ab176d423da79c92c44c6b87ae0854ff55871a004c44371047ab7f` and preprocessing `90847b4e36d41019b63679de703c24ed38854c23ef5575f8c3f920392998b68d`. |
| Frozen source and bundle | Notebook 08 `cinematch-08-ecc3331475380f9d`. The merge preserved the frozen model source. The offline run verified the Notebook 08 reference, runtime bundle and upstream manifest and file hashes. Raw deployment manifest SHA-256 `4396db0ada3465623bf4078b569750a3dc2a7b1ab0e247e7a05826235c6f7322`. Notebook 09 remains experimental. |
| 5,000 historical cases | 2,500 movie and 2,500 personal rankings, scores and metrics matched under the release tolerances using the exact CPU bundle on Linux. |

The [Phase 3 performance report](phase3_performance_benchmark.md) records a 60.13 ms warm personalized P95, a 9.78 s cold request, 197.60 s ML readiness and full use of the 2 GiB WSL swap budget. The tests cover local production mode. Public availability, hosting capacity and production email remain outside the Phase 3 closure.
