# CineMatch final completion report

CineMatch preserves two generations of the recommendation project. The original content-based source is available as **v1.0.0**. The standalone hybrid library is published as [v2.0.0](https://github.com/nandan075/Movie_recommender/releases/tag/v2.0.0) and uses the frozen Notebook 08 model. The full-stack implementation is recoverable through its archival branch. [GitHub repository](https://github.com/nandan075/Movie_recommender)

## GitHub versions and archive

| Branch | Snapshot | Purpose |
| --- | --- | --- |
| [`archive/legacy-5000-movies`](https://github.com/nandan075/Movie_recommender/tree/archive/legacy-5000-movies) | `8eaa91925022d7e470aae4fc147afaf72e873784` | [v1.0.0 historical source release](https://github.com/nandan075/Movie_recommender/releases/tag/v1.0.0) |
| [`archive/fullstack-complete`](https://github.com/nandan075/Movie_recommender/tree/archive/fullstack-complete) | `343757e53dd983db9fbb281316988a1f3b1fbfe0` | Full-stack recovery snapshot, also referenced by `fullstack-archive-v0.4` |
| [`main`](https://github.com/nandan075/Movie_recommender/tree/main) | `9b5fb71314e31b29c0673b8594fa830b70d4236c` | [v2.0.0 standalone ML source release](https://github.com/nandan075/Movie_recommender/releases/tag/v2.0.0) |

The v1.0.0 commit contains the original Flask app, HTML template, README, Python dependency list and former hosting configuration. It selects five similar movies from a precomputed cosine-similarity matrix over a catalogue documented as TMDB 5,000+. The source snapshot references `movies.pkl` and `similarity.pkl` on Google Drive. Both files were recovered to the ignored `artifacts/legacy-v1/` directory. Their sizes are 57,828,365 and 184,781,252 bytes respectively. Their local digests are recorded in the private `SHA256SUMS` file. The archive preserves the downloaded bytes without deserializing the files. The GitHub release includes the original source archive. [Legacy release notes](https://github.com/nandan075/Movie_recommender/releases/tag/v1.0.0)

The full-stack snapshot includes React, NestJS, FastAPI, PostgreSQL and Prisma, Redis, BullMQ, authentication, catalogue and recommendation APIs, watchlists, favorites, ratings, reviews, caching and background jobs. It retains the Phase 1–4 tests, Compose and deployment configurations, externally stored model requirements and recovery instructions. [Archived deployment runbook](https://github.com/nandan075/Movie_recommender/blob/archive/fullstack-complete/docs/phase4_drive_cloud_runbook.md)

The ML tree removes the application layers and infrastructure. It preserves the original Notebooks 01–09, training sources, `cinematch/` Python API, release and benchmark scripts, tests, cards, evaluation documentation and the output-free inference demonstration. [PR #8](https://github.com/nandan075/Movie_recommender/pull/8) · [Python API](inference_api.md)

## Model, artifacts and security

CineMatch v2.0.0 serves **1,538,596 movies** from `cinematch-08-ecc3331475380f9d`. The movie `rollback` route uses up to 1,000 hybrid candidates, a linear first-stage shortlist of up to 500 candidates, and LightGBM LambdaRank. The personalized `sparse_0` route retains the verified Notebook 04 features and ranker. The original pipeline uses 384-dimensional multilingual Sentence-BERT vectors, FAISS semantic search, and 64-factor collaborative filtering. Popularity and preference-based onboarding serve empty and sparse profiles. Notebook 09 is retained as research. [Model architecture](model_architecture.md) · [Model card](../MODEL_CARD.md)

All 19 runtime files verified against the pinned manifest. The reviewed runtime occupies 5,523,289,381 bytes (5.14 GiB). Existing artifacts and runtime sources remain byte-identical. The expanded bundle, artifact checksums, cards and runtime dependency list are staged in private local storage. [Artifact inventory](release_artifacts.json) · [Private reconstruction](deployment_preparation.md)

PyArrow moved to **27.0.0** and the build backend to **setuptools 84.2.1**, covering the published Arrow/Brotli and setuptools fixes reviewed for this release. The remaining known advisories concern TorchScript, LightGBM contribution prediction and optional Pillow ImageMath. These paths are outside supported CineMatch inference. Model loading verifies the exact trusted files before invoking native readers. [Dependency security review](dependency_security.md)

## Replayed evaluation and tests

| Notebook 08 route | Replayed queries | Historical NDCG@10 | Recall@10 | Precision@10 | Candidate recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Movie `rollback` | 2,500 | 0.075294 | 0.009296 | 0.07336 | 25.86% |
| Personal `sparse_0` | 2,500 | 0.214135 | 0.044096 | 0.19888 | 17.13% |

The installed v2 wheel with patched PyArrow reproduced all **5,000** ordered recommendation lists exactly. Score comparisons used `atol=1e-6` and `rtol=1e-5`. Query-level NDCG@10 and candidate recall matched within `1e-10`. The 10.30% movie NDCG@10 improvement over the Notebook 04 replay comes from the historical Notebook 07 comparison. Both selected policies had zero relevant cold items in their frozen top-ten evaluations. Functional cold-anchor, new-user and sparse-history requests returned valid recommendations. [Evaluation and limitations](model_evaluation.md)

The verified Python 3.13 CPU builds passed Ruff, notebook checks and all 54 automated tests. All four v2 demo cells ran offline against the full bundle. After the merge, the installed-package smoke loaded all 1,538,596 entries and confirmed movie search, movie ranking, personalized ranking and onboarding. [Final PR CI](https://github.com/nandan075/Movie_recommender/actions/runs/52701165799) · [Post-merge CI](https://github.com/nandan075/Movie_recommender/actions/runs/52701649424) · [Demo notebook](../examples/CineMatch_Recommendation_Demo.ipynb)

## CPU benchmark

On the 16 GB laptop the v2 run measured a **149.10 s** verified load and **6.54 GiB peak RSS**. Over 100 resident requests per route, movie P50/P95/P99 were **39.60/169.50/665.26 ms** and personalized P50/P95/P99 were **14.76/127.44/295.79 ms**. The earlier 67.49 s load and 76.67/56.63 ms P95 values are retained as a baseline. The v2 run showed slower load and roughly 2.2× higher P95 on a paging WSL guest. [Benchmark setup and comparison](inference_benchmark.md)

## Publication scope and cost

The **MIT** license covers original software. MovieLens 32M permits research and redistribution of qualifying transformations with the same license conditions and acknowledgment. Permission is required for commercial or revenue-bearing use. The exact TMDB-derived snapshot and associated rights for catalogue redistribution or transfer of the combined derived model remain unverified. The private release contains catalogue fields, embeddings, indexes, factor weights, rankers and training interactions, so model publication requires clearance covering the whole payload. [Data card](../DATA_CARD.md) · [Dataset terms and provenance](dataset_documentation.md)

| Platform | Publication status |
| --- | --- |
| GitHub source | [v1.0.0 historical source release](https://github.com/nandan075/Movie_recommender/releases/tag/v1.0.0) and [v2.0.0 standalone ML source release](https://github.com/nandan075/Movie_recommender/releases/tag/v2.0.0) |
| Hugging Face model | Awaiting documented transfer rights and authenticated publisher access |
| Kaggle model or dataset | Awaiting documented transfer rights and authenticated publisher access |
| Kaggle demo | Source and private local execution verified. Kaggle runtime and outputs await the authorized attached model and account |

Use the official clients locally for sign-in and run the Kaggle notebook on the verified CPU runtime before publishing. Once published, record real model revisions and notebook URLs after download and inference checks. Actual expenditure was **₹0**. [Publication and authentication instructions](publication.md)

## Acceptance checklist

- [x] Original source verified, archived and released as v1.0.0.
- [x] Full-stack archive, deployment configuration and recovery tag verified.
- [x] v2 package metadata, model architecture, frozen weights and nine notebooks preserved.
- [x] Dependency security review and targeted fixes completed for the supported inference path.
- [x] All 19 artifacts and all 5,000 historical ranking cases verified.
- [x] Clean installation, Ruff and all 54 automated tests passed.
- [x] Offline demo and full-model CPU benchmark completed.
- [x] Documentation, model reconstruction steps and private publication materials prepared.
- [x] PR #8 merged and default branch synchronized.
- [x] Post-merge CI and offline model smoke passed.
- [x] Exactly two formal GitHub releases are published.
- [ ] Rights cleared for external transfer of the trained bundle.
- [ ] Hugging Face model and Kaggle artifacts published and independently downloaded.
- [ ] Kaggle demo published, run against authorized artifacts and linked across platforms.
- [x] Local package and archival snapshots delivered without PyPI, a web deployment or retraining.
- [x] Zero expenditure.

## Resume bullets

- Built and packaged a CPU-based hybrid recommender over **1.54 million movies** using multilingual Sentence-BERT, FAISS, 64-factor matrix factorization and LightGBM LambdaRank.
- Reproduced **5,000 frozen recommendation rankings** across two product paths, validating historical NDCG@10 of **0.075294** for movie recommendations and **0.214135** for personalization.
- Added **19 package tests** to a **54-test suite**, verified a 5.14 GiB inference bundle, and profiled resident CPU ranking and peak memory on a 16 GB laptop.
