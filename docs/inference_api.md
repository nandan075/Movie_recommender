# Python inference interface

Install the `cinematch` package on Python 3.13 and point it at approved local artifacts. One instance holds the model, catalogue and indexes for reuse.

| Call | Contract |
| --- | --- |
| `CineMatch.from_artifacts(path)` | Loads the pinned complete Notebook 08 bundle after manifest and payload checks. |
| `CineMatch.from_pretrained(repo_id, revision=sha, cache_dir=..., local_files_only=False)` | Optional Hub support using a full model repository commit SHA and the reviewed bundle. Downloads to a persistent per-repo, per-revision directory. An already staged bundle loads without a network call. |
| `model.search_movies(query, top_k=10)` | Case-insensitive literal title search. Exact titles precede prefixes and substrings. Returns `Movie` values. |
| `model.get_movie(movie_id)` | Returns title, original title, year, language, genres and whether the canonical catalogue row had collaborative training support. |
| `model.recommend_movie(movie_id, top_k=10)` | Notebook 08 movie `rollback` ranking with the input movie excluded. |
| `model.recommend_user(ratings, top_k=10, user_id=None)` | Selected personalized policy. Each interaction uses a canonical ID, rating in [0.5, 5] and an optional Unix timestamp in seconds. Omitted timestamps use the call time. Empty history falls back to popularity. |
| `model.recommend_new_user(genres=(), languages=(), favorites=(), top_k=10)` | Popularity, genre/language filters or favorite-based semantic ranking. |

Top-K ranges from 1 through 50. Results use `movie_id`, `rank`, `score`, `strategy` and `model_version`. Scores belong to the selected route and should not be compared across routes. Canonical IDs are zero-based catalogue IDs from this exact snapshot. Missing inputs, tampered manifests, invalid IDs and invalid request parameters raise exceptions.

The local loader verifies all files on each construction. Cache reuse means avoiding repeat downloads, with the model resident across subsequent predictions. The lookup uses the catalogue already loaded by the ranking engine. Track the original user timestamps to interpret personal history in order. Avoid exposing user histories or training user identifiers.

Only process digest-verified trusted artifacts. Release pins preserve the evaluated Intel/AMD CPU baseline. The [publication guide](publication.md) covers dependency advisories and the exact Hub handoff.
