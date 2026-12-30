# CineMatch

## Project roadmap

- Model development and Phase 1 are closed.
- Phase 2 is closed at `v0.2.0-phase2`. [Closure report](docs/phase2_closure_report.md)
- Phase 3 is closed at `v0.3.0-phase3`. [Closure report](docs/phase3_closure_report.md)
- Phase 4 prepares a zero-cost self-hosted demo. [Acceptance report](docs/phase4_completion_report.md)
- The Phase 4 extension checks a laptop-independent cloud pilot and private Drive staging. [Feasibility](docs/phase4_cloud_feasibility_report.md)

## Application

CineMatch combines semantic retrieval, collaborative filtering and hybrid ranking to help users discover movies through the full PostgreSQL catalogue. Browse the catalogue or create an account for ratings, reviews, collections and member recommendations. The interface includes title suggestions, filters, movie metadata and resilient artwork fallbacks.

```mermaid
flowchart LR
  Browser[React and TypeScript] --> Proxy[Nginx HTTPS]
  Proxy --> FE[React SPA and Vite assets]
  Proxy --> API[NestJS and Prisma]
  API --> PG[(PostgreSQL)]
  API --> Redis[(Redis and BullMQ)]
  API --> Engine[FastAPI and Notebook 08]
```

![CineMatch homepage](docs/phase3-screenshots/home-desktop.png)

See the [movie detail screenshot](docs/phase3-screenshots/movie-desktop.png) and [mobile recommendations](docs/phase3-screenshots/recommendations-mobile.png). Captures use the artwork fallback. The [frontend design](docs/phase3_frontend_design.md) covers the account, catalogue and discovery routes.

For development, use the [environment guide](docs/phase2_deployment_guide.md) and the local Compose file. For a production-mode demo with all 1,538,596 movies, use the [runbook](docs/production_runbook.md) and [.env.demo.example](.env.demo.example). The stack runs at `https://localhost:8443/` once the model is ready. It uses the existing machine and costs ₹0 in third-party hosting charges. Public access requires a separate approved demo window. See the [hosting comparison](docs/phase4_free_hosting_comparison.md), [resource measurements](docs/phase4_resource_audit.md) and [performance results](docs/production_performance_report.md).

The [production architecture](docs/production_architecture.md) explains private service networking, short-lived access tokens, secure refresh cookies, migrations and BullMQ. The [backup and recovery guide](docs/backup_and_recovery.md) covers the verified catalogue copy and rollback. Password-reset email remains disabled in production.

## Phase 2 backend

Phase 2 adds PostgreSQL-backed accounts and sessions, ratings, reviews, private collections, consented activity, member recommendations, Redis and maintenance jobs. The [Phase 2 report](docs/phase2_completion_report.md) records validation and open items. See the [deployment instructions](docs/phase2_deployment_guide.md) and [API reference](docs/phase2_api_reference.md).

## Full-stack Phase 1

**Phase 1 is closed.** The [closure report](docs/phase1_closure_report.md) records the three merges, 108 passing tests and post-merge verification with the real catalogue and Notebook 08. Use [v0.1.0-phase1](https://github.com/nandan075/Movie_recommender/tree/v0.1.0-phase1) for this baseline.

The [final Phase 1 report](docs/phase1_final_acceptance.md) covers real-data acceptance, the [Docker runbook](docs/phase1_docker_verification.md) shows how to run the stack, and the [CPU benchmark](docs/phase1_performance_benchmark.md) compares Windows and WSL2. React browses and searches PostgreSQL through NestJS. NestJS calls FastAPI for similar movies and personal previews, then adds titles in rank order. The catalogue remains usable when inference is unavailable. See [local setup](docs/development_setup.md).

See the [original foundation report](docs/phase1_report.md), [service architecture](docs/fullstack_architecture.md), [database diagram](docs/database_schema.md), [API conventions](docs/api_conventions.md), [catalogue contract](docs/catalog_import.md) and [placement learning notes](docs/phase1_learning_notes.md).

## Final validation and Python inference

[Notebook 08](notebooks/08_final_model_validation.ipynb) is frozen at `cinematch-08-ecc3331475380f9d` with movie `rollback` and personal `sparse_0`. Notebook 09 improved experimental shortlisting, but no challenger qualified. Neither selected route returned a relevant cold item in the held-out top ten. The full release and 1,538,596-row PostgreSQL catalogue were verified locally. For a new installation, follow the [CPU release instructions](docs/deployment_preparation.md#local-cpu-release).

Read the [architecture](docs/model_architecture.md), [evaluation and local tests](docs/model_evaluation.md), [Python interface](docs/inference_api.md), [artifact contract](docs/artifact_manifest.md), [Kaggle and assembly instructions](docs/deployment_preparation.md) and [limitations](docs/known_limitations.md).

## Project

CineMatch builds a multilingual movie catalogue and evaluates semantic retrieval, biased matrix factorization, and two LightGBM LambdaRank models on historical MovieLens interactions. Its catalogue keeps linked movies, TMDB-only movies, MovieLens-only movies, and unrated titles. This repository contains the ML pipeline and Kaggle notebooks.

## Datasets

| Dataset | Kaggle identifier | Required files |
| --- | --- | --- |
| [TMDB Movies Daily Updates](https://www.kaggle.com/datasets/alanvourch/tmdb-movies-daily-updates) | `alanvourch/tmdb-movies-daily-updates/versions/1090` | `TMDB_all_movies.csv`. The loader also records `etl_state.json` when present. |
| [MovieLens 32M mirror](https://www.kaggle.com/datasets/liuweiq/movielens-32m-2023-10) | `liuweiq/movielens-32m-2023-10/versions/2` | `movies.csv`, `ratings.csv`, `links.csv`. Optional `tags.csv` adds pre-cutoff text. |
| [Official GroupLens MovieLens 32M](https://grouplens.org/datasets/movielens/32m/) | Official download fallback | The GroupLens ZIP supplies all four CSVs and the release README. |

Acknowledge GroupLens and TMDB when publishing results. GroupLens restricts commercial use and requires any redistribution to retain its original conditions. The TMDB snapshot’s Kaggle license field says Apache 2.0. TMDB’s underlying API terms separately contain a restriction on use of TMDB content in connection with ML or AI. See [dataset documentation](docs/dataset_documentation.md) for the scope of the two sources and the permission to check before running the real TMDB workflow.

## Run on Kaggle

1. Import each notebook into its own private Kaggle notebook. The notebooks embed their Python source.
2. In the **01** editor, use **Add Input → Datasets** to attach both sources before saving. The notebook introduction gives the interactive commands for the pinned versions. Enable Internet for source download fallbacks.
3. Use **Save Version → Save & Run All** and wait for a complete `manifest.json` in the **Output** tab of each stage.
4. In each downstream notebook, use **Add Input → Notebook Output** to attach the saved versions in the table. Enable Internet in **02** to download the pinned sentence encoder.
5. Use matching `smoke` settings in Notebooks 01–04. Notebook 05 can run a reduced experiment on either a complete full-mode set or a complete smoke-mode set. Keep dependency installation enabled unless the notebook environment already has the required packages.

| Notebook | Attach | Accelerator | Output folder under `/kaggle/working` |
| --- | --- | --- | --- |
| [01 Data preprocessing](notebooks/01_data_preprocessing.ipynb) | TMDB and MovieLens | CPU | `01_preprocessing/` |
| [02 Sentence-BERT](notebooks/02_sentence_bert.ipynb) | 01 output | GPU | `02_content/` |
| [03 Matrix factorization](notebooks/03_matrix_factorization.ipynb) | 01 output | GPU | `03_mf/` |
| [04 Hybrid LambdaRank](notebooks/04_hybrid_lightgbm_ranker.ipynb) | 01, 02, and 03 outputs from the same run | CPU | `04_hybrid/` |
| [05 Recommendation optimization](notebooks/05_recommendation_optimization.ipynb) | 01, 02, 03, and 04 outputs from the same run | CPU, optional GPU for MF retrieval | `05_optimization/` |
| [06 Retrieval and ranking optimization](notebooks/06_retrieval_ranking_optimization.ipynb) | 01–05 outputs with the same preprocessing fingerprint and upstream manifests | CPU, optional installed FAISS CUDA | `06_optimization/` |
| [07 Advanced ranking optimization](notebooks/07_ranking_optimization.ipynb) | 01–06, using the exact saved versions referenced by 06 | CPU | `07_ranking_optimization/` |
| [08 Final validation](notebooks/08_final_model_validation.ipynb) | 01–07, exact outputs used by 07 | CPU | `08_final_models.zip` |

See the [Kaggle execution guide](docs/kaggle_execution_guide.md) for exact artifact names, storage and runtime estimates, resume instructions, and output-handle fallbacks.

## Code and evaluation

- `src/data/` discovers, validates, unifies, and splits both sources.
- `src/models/` implements content and collaborative retrieval. Movie IDs are aligned across Parquet, NumPy, and FAISS.
- `src/ranking/` constructs candidate features and fits separate movie and personalized LambdaRank models.
- `src/evaluation/` builds historical queries, measures performance, and writes comparison plots.
- `configs/defaults.json` sets shared and stage-level notebook defaults.
- `tools/build_notebooks.py` regenerates the notebooks from their source. `tests/` contains the CPU smoke suite. Generated datasets and models belong in the ignored `artifacts/` directory for local work.

Read the [architecture](docs/architecture.md) and [evaluation protocol](docs/evaluation_protocol.md) for the ID, chronology, candidate, and feature contracts. Full-data language coverage and model results are generated when the Kaggle notebooks run.

## Local verification

Install the dependencies with `python -m pip install -r requirements.txt`, regenerate with `python tools/build_notebooks.py`, and run `python -m pytest -q`. The tests validate notebook JSON and every Python cell, and execute all eight workflows on a synthetic multilingual fixture with CPU FAISS, PyTorch, and LightGBM. Set `CINEMATCH_TEST_ENCODER` to the path of a downloaded MiniLM snapshot to run the fixture with the real encoder. The default fixture encoder is deterministic and requires no model download.
