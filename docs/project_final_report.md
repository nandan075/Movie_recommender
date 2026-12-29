# CineMatch engineering report

CineMatch is a portfolio movie-discovery application using PostgreSQL, NestJS, React and a private CPU recommendation worker. It includes catalogue search and filtering, movie-to-movie results, personalized onboarding, recommendations for members, reviews, ratings, watchlists and favorites. The full catalogue has 1,538,596 available movies. Sessions, user preferences and account data are stored separately from the catalogue.

| Phase | Delivered work | Evidence |
| --- | --- | --- |
| ML through Notebook 08 | Reproducible Kaggle stages for catalogue preparation, multilingual Sentence-BERT, matrix factorization, hybrid retrieval, LightGBM ranking and frozen validation. | [Model evaluation](model_evaluation.md), [replay procedure](deployment_preparation.md#local-cpu-release) |
| Phase 1 | React, NestJS, FastAPI and Prisma foundation, private model assembly, catalogue import, HTTP contracts and full-data Docker verification. | [Phase 1 closure](phase1_closure_report.md) |
| Phase 2 | Accounts, protected collections, ratings and reviews, Redis caching, queue maintenance, SQL migrations and security controls. | [Phase 2 closure](phase2_closure_report.md) |
| Phase 3 | Production frontend flows, mobile and desktop support, tests, same-origin HTTPS proxy and operational reporting. | [Phase 3 closure](phase3_closure_report.md) |
| Phase 4 | Checked free quotas, selected local production demo, reusable isolated startup, a catalogue-only seed, backup and restore, operations runbook and CI freeze checks. | [Acceptance and final state](phase4_completion_report.md) |

## Model quality

The frozen Notebook 08 engine `cinematch-08-ecc3331475380f9d` selects movie `rollback` and personal `sparse_0`. Its historical NDCG@10 was 0.075294 for movie and 0.214135 for personal, and candidate recall reached 25.86% and 17.13%. The historical replays validate stability within the release's score tolerances. Cold-start fallback works operationally. The held-out top ten contained zero relevant cold items on both selected routes, so new-title relevance remains an open quality issue. Notebook 09 remains experimental. [Historical evaluation](model_evaluation.md), [Phase 1 acceptance](phase1_final_acceptance.md#c-model-verification)

## Deployment and availability

Phase 4 uses the complete six-container stack on the existing laptop. No paid resources or credits were used. There is a ₹0 third-party hosting charge with the existing device and network. Public service requires owner approval, content permissions and verified access controls, and would remain a temporary supervised deployment. A recording of the private app is a practical placement alternative where sharing access is unavailable. [Architecture](production_architecture.md), [performance](production_performance_report.md), [runbook](production_runbook.md)

The tested target is suitable for a supervised placement walkthrough. It retains secure site controls and the full frozen engine. The evidence covers short controlled workloads on one host. Public uptime, multi-host service authentication, high-concurrency capacity, secure password-reset email and cold-item quality are separate release considerations. Review the two advisories matched against the frozen Python stack before exposing the application. [Security and recovery](phase4_completion_report.md#performance-security-and-recovery)
