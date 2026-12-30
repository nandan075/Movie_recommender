# CineMatch v2.0.0 model architecture

Use the Python package under `src/inference` with a verified bundle. The notebooks produce inputs and validate the actual serving functions. A request never executes a notebook.

## Similar movies

The canonical ID is the integer row in the frozen union catalogue. Loader checks bind catalogue keys, embedding rows, factor IDs and the Notebook 06 canonical map to that snapshot.

1. Notebook 06 uses conditioned weighted reciprocal rank fusion of co-occurrence, global popularity, and genre and language popularity. Base-training ratings provide popularity and positive co-occurrences. This produced no relevant cold candidates in the Notebook 07 test.
2. Rollback uses the unmodified pool. Conditional routing keeps it for warm anchors. For an anchor with no factor or no base interactions, the content route merges semantic neighbors and hybrid candidates, removes repeats, and orders the eligible union by cosine. It can operate without collaborative scores.
3. The three reserve variants also change warm queries. Search the selected Notebook 06 FAISS configuration over Notebook 02 multilingual MiniLM embeddings. Filter by release, exclusions and zero base-training counts. Allocate at most 50, 100 or 200 of 1,000 places to semantic results. Interleave them at evenly spaced ranks, preserving order within each list. This avoids placing a whole source at the bottom of the fusion-order feature. Unfilled slots revert to hybrid candidates.
4. For hybrid queries, compute the original light features, including source membership, rank, normalized score and missingness. Apply the saved linear model with zero-filled missing values, then compute rich features for the top 500. The original LambdaRank booster receives NaNs and the same ordered columns. The final ranking has no cold-slot guarantee. The cold-anchor cosine route uses its own scale.

The base model sees a changed candidate distribution. Stage scores split by collaborative availability, retrieval, retention and hits are measured separately. The full-catalogue index is reused because most catalogue items lack base interactions. Notebook 08 compares filtered results with a blocked exact search over cold embeddings on up to five validation queries. It measures FAISS fill and latency on up to forty. This estimates room for improvement and the memory cost of a separate index, without assuming its speed.

## Personalized and new users

Notebook 04 combines semantic neighbors, matrix-factorization candidates and popularity, then applies its saved personal LightGBM model. A known factor requires the original user namespace and minimum history. The query uses the last three positive ratings (at least four) and excludes consumed IDs. New users can supply genres, languages or favorite films. Popularity alone is a global fallback. Histories of one or two interactions can use a normalized mean of liked embeddings if validation selects that route. With no positive anchors or eligible user factor the optimized route skips ranker construction. Notebook 07's personal model remains experimental.

## Future additions

`src/inference/ingestion.py` implements offline semantic snapshots. Existing keys resolve to frozen IDs. Append new rows to an ordered additions list and rebuild a separate FlatIP index. Both directions can be searched with `SemanticSnapshot.neighbors`. Base indexes, TF-IDF, rating counts and learned features are immutable. Additions do not enter the production hybrid pool until a new catalogue release.
