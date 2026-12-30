---
language:
  - multilingual
tags:
  - recommender-system
  - movie-recommendation
  - faiss
  - lightgbm
license: other
---

# CineMatch v2.0.0 model card

## Model and provenance

The v2.0.0 Python software loads frozen model **`cinematch-08-ecc3331475380f9d`**. Trained in the original CineMatch Notebook 01–07 pipeline and selected by Notebook 08. The movie route uses conditioned weighted reciprocal-rank fusion, a learned light first stage and a LightGBM LambdaRank reranker. It uses up to 1,000 candidates and a 500-item shortlist. Personal ranking uses the Notebook 04 hybrid features and the `sparse_0` policy. The corpus includes 1,538,596 canonical movies.

The underlying features include 384-dimensional multilingual MiniLM sentence embeddings, FAISS indexing, TF-IDF and 64-dimensional factorization with rating and metadata signals. Stored vectors, indexes and weights remain byte-identical in the standalone package. The [verified artifact list](docs/artifact_manifest.md) and [evaluations](docs/model_evaluation.md) describe provenance.

## Intended use and limits

Use CineMatch for recommendation experiments, controlled demonstrations, title browsing and transparent comparison with historical retrieval/ranking baselines. Respect content-access and dataset terms. Treat ratings and model scores as exploratory signals. Avoid making decisions about people or inferring protected traits. The trained model and data-derived artifacts have separate rights from the MIT-licensed project code.

Empty profiles use popularity. Preferences and favorites support onboarding. Movies without collaborative history can still be used as semantic/catalogue anchors. Neither selected route returned a relevant cold movie in the measured held-out top ten. Popularity bias, language representation, missing movie descriptions and the repeated benchmark cohorts limit generalization.

## Evaluation and hardware

On 2,500 held-out queries per mode, the movie route reached NDCG@10 0.075294, recall@10 0.009296 and pool recall 25.86%. Personal ranking reached NDCG@10 0.214135, recall@10 0.044096 and pool recall 17.13%. Notebook 09 remains experimental.

The reviewed CPU bundle takes about 5.14 GiB of disk. Use Python 3.13 and the pinned dependencies. A 16 GB machine has been used for sequential loading, replay and benchmarking with the full catalogue. Run the supplied benchmark in the target environment before capacity planning. [CPU benchmark](docs/inference_benchmark.md)

## Use and licensing

```python
from cinematch import CineMatch

model = CineMatch.from_artifacts("artifacts/final")
for row in model.search_movies("Interstellar", top_k=3):
    print(row.movie_id, row.title)
```

The original software and notebooks are available in the [GitHub v2.0.0 source release](https://github.com/nandan075/Movie_recommender/releases/tag/v2.0.0). The preferred Hub model name is `nandan075/CineMatch`, pending account verification, rights and artifact upload. The [Kaggle-format demo](examples/CineMatch_Recommendation_Demo.ipynb) can run with private verified artifacts. See the [data card](DATA_CARD.md) and [publication gates](docs/publication.md).
