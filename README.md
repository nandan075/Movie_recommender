# CineMatch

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
5. Use the same `smoke` setting in every notebook. Keep dependency installation enabled unless the notebook environment already has the required packages.

| Notebook | Attach | Accelerator | Output folder under `/kaggle/working` |
| --- | --- | --- | --- |
| [01 Data preprocessing](notebooks/01_data_preprocessing.ipynb) | TMDB and MovieLens | CPU | `01_preprocessing/` |
| [02 Sentence-BERT](notebooks/02_sentence_bert.ipynb) | 01 output | GPU | `02_content/` |
| [03 Matrix factorization](notebooks/03_matrix_factorization.ipynb) | 01 output | GPU | `03_mf/` |
| [04 Hybrid LambdaRank](notebooks/04_hybrid_lightgbm_ranker.ipynb) | 01, 02, and 03 outputs from the same run | CPU | `04_hybrid/` |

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

Install the dependencies with `python -m pip install -r requirements.txt`, regenerate with `python tools/build_notebooks.py`, and run `python -m pytest -q`. The tests validate notebook JSON and every Python cell, and execute all four workflows on a synthetic multilingual fixture with CPU FAISS, PyTorch, and LightGBM. Set `CINEMATCH_TEST_ENCODER` to the path of a downloaded MiniLM snapshot to run the fixture with the real encoder. The default fixture encoder is deterministic and requires no model download.
