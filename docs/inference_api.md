# Python inference interface

Run from the repository root with the matching model release and dependencies. The typed dataclasses in `src.inference.schemas` describe the requests. Pass their fields as keywords. Loading verifies the files and initializes models and indexes once.

```python
from src.inference.engine import RecommendationEngine
from src.inference.schemas import Interaction, SimilarRequest
from dataclasses import asdict

engine = RecommendationEngine.from_artifacts(artifact_dir="artifacts/final")
print(engine.health())
movies = engine.recommend_similar(**asdict(SimilarRequest(movie_id=123, limit=10)))
history = [Interaction(movie_id=123, rating=4.5, timestamp=1700000000)]
personal = engine.recommend_for_user(user_history=history, limit=10)
popular = engine.get_popular_movies(limit=10)
onboarding = engine.recommend_for_new_user(
    genres=["Action", "Thriller"], languages=["Telugu", "English"], limit=10)
similar = engine.recommend_for_new_user(favorites=[123, 456])
```

- IDs are zero-based integers in the active catalogue. Resolve TMDB and MovieLens keys before calling. The example IDs assume a full catalogue. The default maximum limit is 50, configurable at validation. Fewer than the requested number can be returned.
- History accepts a list of interactions or dictionaries with exactly `movie_id`, `rating` (0.5–5) and `timestamp` (nonnegative Unix seconds through now). The latest event wins per movie. All consumed movies are excluded. A trusted optional `user_id` must map to an original training user. Never map a new application account to a MovieLens user by numeric coincidence.
- Preferences accept up to 50 values per list. Use ISO language codes or supported names from `LANGUAGE` in engine.py. Case-insensitive alternatives within each category are combined with AND across categories. With favorites, filters apply to a bounded semantic neighbor set. Unknown filters can yield an empty list.
- Responses are JSON-compatible lists of `Recommendation` objects with integer `movie_id`, one-based `rank`, numeric `score`, `strategy` and `model_version`. Scores are model margins, cosine similarities or popularity tie-breaking scores. They are uncalibrated and incomparable across routes.
- `health()` reports initialization readiness, model version, smoke flag and row counts. Only expose readiness after successful loading. Startup failures include missing files, invalid manifests, incompatible schemas and native model-loading errors. Invalid request values raise `ValueError`. An empty candidate set is a normal empty list.

## Offline additions

```python
from src.inference.ingestion import build_sidecar, SemanticSnapshot

mapping = build_sidecar(engine, [
    {"key": "tmdb:99000001", "title": "Example", "genres": ["Drama"]}
], "artifacts/additions-v1")
snapshot = SemanticSnapshot(engine, "artifacts/additions-v1")
neighbors = snapshot.neighbors(mapping["tmdb:99000001"])
```

Use a fresh directory and already released titles. Provide the resolved canonical `tmdb:<id>` or `ml:<id>` key, including any known cross-dataset linkage. Supply optional `overview`, `original_title` and lists of genres, keywords, cast, directors and tags. The utility uses Notebook 02's text order, pinned encoder revision, maximum length and unit normalization. It may need the model download on first use. An all-existing batch returns the ID map without creating an index. Keep each release's ordered additions list to preserve IDs across rebuilds.
