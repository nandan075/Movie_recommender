# Pipeline architecture

```mermaid
flowchart LR
    T[TMDB] --> P[01 Catalogue union and chronological windows]
    M[MovieLens 32M] --> P
    P --> S[02 Content vectors, FAISS and TF-IDF]
    P --> F[03 Biased matrix factorization]
    P --> H[04 Movie and personalized LambdaRank]
    S --> H
    F --> H
```

## Identity and content

The catalogue relation uses validated external identifiers. TMDB IDs are the join key from MovieLens's `links.csv`. When a link conflicts with an available TMDB IMDb ID, the MovieLens row stays separate. Multiple MovieLens IDs sharing a direct TMDB ID map to the same internal row. Unlinked MovieLens IDs receive independent keys. Each run sorts these stable source keys and assigns contiguous internal IDs, which may change across source snapshots. Mapping tables keep source identities available. Artifact identity ties the model outputs to one catalogue and split run.

Semantic retrieval encodes original and display titles, genres, keywords, cast, directors, pre-cutoff tags, and overviews where available. L2-normalized embeddings are checkpointed to a disk-backed matrix, and FAISS stores rows in the same order. Small catalogues use exact inner product, and full runs use IVF-Flat with configurable probing. The character scripts in the original text remain available both to the encoder and to the Unicode TF-IDF tokenizer. Storage grows with catalogue size and embedding dimension.

## Collaborative scoring and hybrid ranking

Matrix factorization optimizes regularized MSE on sparse `(user, movie, rating)` triples. The score is the learned global bias, user and item biases, and the dot product of user and item factors. The best checkpoint follows the early base development window. Movie similarity uses normalized item vectors. Unknown users can use item similarity from known history, and users without an anchor or a learned profile get popularity recommendations.

The ranker unions semantic, collaborative and popularity retrieval over eligible candidates. Movie mode uses an anchor movie. Personalized mode uses the recent liked movies in a user's history and includes predicted ratings once there is sufficient history and a trained user factor. Both modes use pairwise metadata similarities and training-only popularity counts. Absent scores remain NaN with explicit feature flags. If the query has no usable model or pair features, the final ranking uses base-training movie counts with stable ID ties. Movies with only TMDB metadata and movies with only MovieLens metadata share the same retrieval index.

Stage outputs include inputs' dataset provenance and run IDs, method configuration, library versions, checksums, and measured metrics. LightGBM text models require the matching schema and base artifacts. The project exposes the inference logic through Python modules.
