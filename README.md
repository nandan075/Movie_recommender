# CineMatch

CineMatch v2.0.0 is a standalone, CPU-based movie recommendation library. It searches a **1,538,596-movie** catalogue and ranks movie neighbors or recommendations for a supplied rating history. The project addresses movie discovery across a multilingual catalogue with limited collaborative coverage. It combines TMDB metadata with historical MovieLens 32M interactions.

The approved model is **`cinematch-08-ecc3331475380f9d`**. Notebook 08 selected movie `rollback` and personalized `sparse_0`. Notebook 09 is retained as experimental research. See the [data card](DATA_CARD.md) for exact snapshot sizes and provenance.

## Project versions

| Version | Scope | Source |
| --- | --- | --- |
| v1.0.0 | Original 5,000+ movie content-based recommender using cosine similarity | [Historical branch](https://github.com/nandan075/Movie_recommender/tree/archive/legacy-5000-movies) · [GitHub release](https://github.com/nandan075/Movie_recommender/releases/tag/v1.0.0) |
| v2.0.0 | Standalone hybrid Python recommendation library with 1,538,596 movies | [GitHub release](https://github.com/nandan075/Movie_recommender/releases/tag/v2.0.0) |

The [full-stack archive](https://github.com/nandan075/Movie_recommender/tree/archive/fullstack-complete) preserves the application and deployment instructions for possible future use.

## How it works

```mermaid
flowchart LR
    TMDB[TMDB metadata] --> Normalize[Canonical catalogue and temporal splits]
    ML[MovieLens 32M] --> Normalize
    Normalize --> Content[384-dimensional Sentence-BERT and FAISS]
    Normalize --> CF[64-factor collaborative model]
    Normalize --> Candidates[Conditioned hybrid retrieval]
    Content --> Candidates
    CF --> Candidates
    Candidates --> Movie[Movie first-stage shortlist and LambdaRank]
    Candidates --> Personal[Personal LambdaRank]
    Normalize --> Fallback[Popularity and preference-based onboarding]
    Movie --> API[Python CineMatch]
    Personal --> API
    Fallback --> API
```

Movie ranking applies a light first stage to a pool of up to 1,000 and runs LambdaRank on up to 500 candidates. Personalized ranking preserves the Notebook 04 candidate and feature pipeline selected by Notebook 08. New profiles can use popularity, preferences or favorites. See [model architecture](docs/model_architecture.md) and the [model card](MODEL_CARD.md).

## Install and run

Use **Python 3.13** in a clean virtual environment on Linux or Windows. On Linux, install the system OpenMP runtime required by LightGBM, such as `libgomp1` on Debian. From a checkout containing the ML-only package, run the following.

```bash
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.11.0+cpu'
python -m pip install .
python -m pip check
```

Use a locally authorized, assembled Notebook 08 bundle. The loader verifies the reviewed manifest, every payload checksum, the runtime source hashes, feature order and catalogue mapping. The bundle occupies about **5.14 GiB** on disk. [Assemble or verify the bundle](docs/deployment_preparation.md)

```python
from cinematch import CineMatch

model = CineMatch.from_artifacts("artifacts/final")
matches = model.search_movies("Interstellar")
anchor = next(movie for movie in matches if movie.year == 2014)

similar = model.recommend_movie(anchor.movie_id, top_k=10)
personal = model.recommend_user(
    ratings=[{"movie_id": anchor.movie_id, "rating": 5.0}], top_k=10
)
onboarding = model.recommend_new_user(genres=["Drama"], languages=["English"], top_k=10)
print(model.get_movie(similar[0]["movie_id"]).title)
```

The optional `.[hub]` extra provides `CineMatch.from_pretrained(repo_id, revision=commit_sha)` for authorized Hugging Face repositories after publication. Use a full commit SHA and an approved model bundle. The [Python reference](docs/inference_api.md) covers timestamps, canonical IDs, cache reuse and input errors.

## Historical evaluation

These metrics come from the saved Notebook 08 held-out cohorts, with 2,500 queries per mode. The CPU replay verifies IDs, ranking order, scores and metrics against those cohorts.

| Selected route | NDCG@10 | Recall@10 | Precision@10 | Candidate recall | Hit rate@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Movie `rollback` | 0.075294 | 0.93% | 7.34% | 25.86% | 31.72% |
| Personal `sparse_0` | 0.214135 | 4.41% | 19.89% | 17.13% | 63.04% |

The selected two-stage movie pipeline improved NDCG@10 by 10.30% over the Notebook 04 replay in Notebook 07. Notebook 08 retained the Notebook 04 personalized baseline. Neither selected path returned a relevant cold item in the held-out top ten. Model behavior on cold anchors and new profiles is supported, and cold-item relevance remains weak in the measured evaluation. [Evaluation and comparisons](docs/model_evaluation.md) · [Experimental Notebook 09](docs/notebook09_implementation_report.md)

## CPU benchmarking

On a 16 GB laptop, v2 loaded the verified bundle in 149.10 seconds and peaked at 6.54 GiB RSS. Resident P95 latency was 169.50 ms for movie recommendations and 127.44 ms for personalization. See the [benchmark report](docs/inference_benchmark.md) for cold load, resident and peak memory, and P50/P95/P99 measurements for both recommendation routes.

## Reproduce and review

- Keep Notebooks [01–09](notebooks/) and their saved outputs in order. Use the [Kaggle reproduction guide](docs/kaggle_execution_guide.md) and the [dataset card](DATA_CARD.md) to identify the exact source snapshot. A fresh source export can change the canonical IDs.
- Try the [recommendation demo notebook](examples/CineMatch_Recommendation_Demo.ipynb) in a Python 3.13 environment with the verified local bundle.
- Public model distribution on [Hugging Face Hub](https://huggingface.co/models) and [Kaggle Models](https://www.kaggle.com/models) awaits redistribution clearance and authenticated publisher access. Follow the [publication checklist](docs/publication.md).
- See [development and tests](docs/development_setup.md), the [benchmark report](docs/inference_benchmark.md) and the [completion report](docs/ml_only_completion_report.md).

Original project code is [MIT-licensed](LICENSE). The datasets, catalogue and learned artifacts have separate rights. CineMatch acknowledges MovieLens / GroupLens, TMDB and the multilingual MiniLM model authors. [Data terms and acknowledgments](DATA_CARD.md)
