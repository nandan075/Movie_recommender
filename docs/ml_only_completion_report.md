# CineMatch ML-only completion report

The standalone CPU inference package, frozen model replay, and documentation are ready for review in draft GitHub PR #8. The full-stack history is archived. Publication of the bundled model and the final tagged release awaits redistribution clearance, account access and release review. [Repository](https://github.com/nandan075/Movie_recommender) · [ML-only pull request](https://github.com/nandan075/Movie_recommender/pull/8)

## Archive and repository structure

The archival branch `archive/fullstack-complete` and annotated tag `fullstack-archive-v0.4` resolve to `343757e53dd983db9fbb281316988a1f3b1fbfe0`. That snapshot includes the Phase 2 and Phase 3 full-stack work and the Phase 4 cloud extension. Shareable work is on `feature/ml-only-release` against `main`. [Archived branch](https://github.com/nandan075/Movie_recommender/tree/archive/fullstack-complete) · [Archived tag](https://github.com/nandan075/Movie_recommender/tree/fullstack-archive-v0.4) · [ML-only branch](https://github.com/nandan075/Movie_recommender/tree/feature/ml-only-release)

| Path | Contents |
| --- | --- |
| `cinematch/` | Public Python API, approved manifest pin, optional revision-pinned Hub loader |
| `src/`, `configs/`, `requirements.txt` | Original preprocessing, encoders, MF, retrieval, ranking, inference and evaluation |
| `notebooks/` | Unchanged Notebooks 01–09 and their embedded sources |
| `scripts/`, `benchmarks/`, `tests/` | Assembly, checksum inspection, full replay, timing and lightweight fixtures |
| `examples/` | Output-free inference demonstration and private Kaggle metadata |
| `docs/` and root cards | Architecture, experiments, datasets, selection, reproduction, release checks and citation |
| `.github/workflows/ml.yml` | Package installation, lint, inference tests and preservation checks |

The ML branch removes the React client, NestJS and FastAPI HTTP layers, PostgreSQL and Prisma, Redis and BullMQ, accounts, sessions, watchlists, ratings and activity endpoints, application containers, cloud deployment and service-specific tests. The existing inference loader and assembly logic were reused. Private notebook outputs and local environments stay outside Git.

## Selected model and artifact scope

`cinematch-08-ecc3331475380f9d` uses the original 1,538,596-movie catalogue, multilingual Sentence-BERT embeddings, a FAISS IVF index (2,048 lists, 64 probes), 64-factor collaborative filtering and metadata signals. The movie `rollback` policy fuses up to 1,000 candidates, shortlists up to 500 through a linear first stage, then reranks with LightGBM LambdaRank. Content handles anchors without collaborative support. Personal `sparse_0` uses the frozen Notebook 04 candidate and LightGBM policy. Preference-based onboarding and popularity handle new and sparse profiles.

The vetted runtime already occupied 5,523,289,381 bytes (5.14 GiB) before conversion and the verified 19 files use the same space afterward. The private delivery ZIP is 5,523,292,397 bytes. The Python wheel is approximately 156 KB and contains code and package metadata. Training artifacts, experimental outputs, checkpoints and private per-query records stay outside the inference bundle. The validated weights, embedding and index bytes remain unchanged. [Architecture](model_architecture.md) · [Per-file artifact hashes and sizes](release_artifacts.json) · [Private assembly](deployment_preparation.md)

## Evaluation and validation

| Selected route | Replayed queries | Historical NDCG@10 | Historical recall@10 | Historical precision@10 | Historical candidate recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| Movie `rollback` | 2,500 | 0.075294 | 0.009296 | 0.07336 | 25.86% |
| Personal `sparse_0` | 2,500 | 0.214135 | 0.044096 | 0.19888 | 17.13% |

The installed wheel reproduced all 5,000 ordered top-10 result lists, with score comparisons at `atol=1e-6` and `rtol=1e-5`, and the compared metrics within `1e-10`. The compared metrics were query-level NDCG@10 and candidate recall for the saved Notebook 08 cohorts. The historical 10.30% movie NDCG@10 improvement over the Notebook 04 replay was recorded by Notebook 07. Both selected policies had zero relevant cold items in the held-out top ten. Notebook 09’s complete saved run also retained both Notebook 08 policies. All 18 files listed in its run manifest verified. [Historical evaluation](model_evaluation.md) · [Cold-start experiments](notebook09_implementation_report.md)

GitHub Actions verified a fresh Python 3.13 CPU installation and imported the installed package outside its checkout. The workflow checked original sources against the archived ML baseline, ran Ruff lint and formatting checks, installed-package import smoke checks, all 54 Python tests and notebook validation. Notebook 09's frozen reporting code emitted one pandas concatenation deprecation warning. A separate, fresh local Linux virtual environment also passed `pip check` and imported the installed package from site-packages. Tests cover both ranking modes, top-K and ID bounds, empty and sparse histories, cold examples, duplicate results, checked manifests and local and cached loading. [Verified Actions run](https://github.com/nandan075/Movie_recommender/actions/runs/52695175130) · [ML workflow](https://github.com/nandan075/Movie_recommender/actions/workflows/ml.yml)

The demonstration notebook ran all four code cells in the fresh Linux environment against the full approved bundle. It displayed actual search, similar-movie, personalized, new-user and cold-anchor results. The run used an offline kernel and kept the executed output in private local storage. [Demo notebook](../examples/CineMatch_Recommendation_Demo.ipynb)

## Installed CPU benchmark

Verification and load took **67.49 s**. The loaded model held **6,313.41 MiB RSS** and peaked at **6,778.04 MiB RSS** inside WSL2 on the existing 16 GB Windows laptop. Each route was measured over 100 sequential resident top-ten requests using four CPU threads. Cold-anchor, onboarding and sparse history checks returned results with the full model. [Benchmark protocol](inference_benchmark.md)

| Route | P50 | P95 | P99 |
| --- | ---: | ---: | ---: |
| Movie | 34.01 ms | 76.67 ms | 452.39 ms |
| Personalized | 11.17 ms | 56.63 ms | 136.96 ms |

## Rights, publication and expenditure

MovieLens 32M permits research under GroupLens conditions. Redistribution and transformations carry those conditions, and revenue use requires permission. The exact TMDB-derived source was identified and fingerprinted. Redistribution rights for its catalogue fields and derivative artifacts, including embeddings, indexes and learned weights, remain unverified. The repository's MIT license covers original code and documentation. Use only authorized saved notebook outputs for local reconstruction. Dependency advisories on the pinned release environment are recorded in the publication guide and require review before general distribution. [Dataset terms](../DATA_CARD.md) · [Publication guide](publication.md)

| Publication target | Status |
| --- | --- |
| GitHub archive | Branch and tag pushed and verified against the archived commit |
| GitHub standalone code | Draft PR #8 and feature branch published for review |
| GitHub release `v1.0.0` | Awaiting release gates and merge authorization |
| Hugging Face model | Awaiting rights clearance and authenticated publisher access |
| Kaggle model or dataset | Awaiting rights clearance and authenticated publisher access |
| Kaggle inference notebook | Source prepared in GitHub. Kaggle execution and publication await the authorized model and account |

Actual expenditure was **₹0**. Verification used the existing laptop, existing saved outputs and standard GitHub Actions. The CPU benchmark measures one resident model. High tail latency, shared memory constraints and weak cold relevance limit the supported scenarios.

## Acceptance checklist

- [x] Full-stack snapshot archived, pushed and recovered by Git refs.
- [x] Application code removed from the ML feature branch.
- [x] Notebooks 01–09 and their original training and experiment history preserved.
- [x] Notebook 08 architecture, weights and selected policies preserved.
- [x] Standalone Python installation verified.
- [x] Movie-to-movie recommendation verified.
- [x] Personalized recommendation verified.
- [x] All 5,000 historical cases matched frozen rankings.
- [x] Runtime artifact inventory and hashes verified.
- [x] CPU memory and latency documented.
- [ ] Hugging Face model published and verified.
- [ ] Kaggle artifact and demo published and verified.
- [x] Documentation, notebook, reconstruction instructions and publication checklist complete.
- [ ] Dataset and model artifact redistribution clearance.
- [x] GitHub Python CI passed.
- [ ] Final GitHub release published.
- [x] Zero expenditure.

## Resume bullets

- Packaged a CPU-based hybrid recommender over 1.54 million canonical movies using multilingual Sentence-BERT, FAISS, 64-factor matrix factorization and LightGBM LambdaRank.
- Verified exact ranking compatibility on 5,000 historical queries across two recommendation modes, reproducing NDCG@10 of 0.075294 for movie recommendations and 0.214135 for personalization.
- Implemented checksum-verified model loading, added 19 package tests to a 54-test suite, and measured resident CPU top-10 P95 latency of 76.67 ms for movie recommendations and 56.63 ms for personalization on a 16 GB laptop.
