# CineMatch data card

## Reviewed inputs and sizes

| Source | Verified snapshot and size |
| --- | --- |
| TMDB-derived Kaggle source | The reviewed Notebook 01 manifest records `TMDB_movie_dataset_v11.csv` with source path under the author `asaniczka` and CSV SHA-256 `0e59237db87590d3118765060ba611b2310c736cff4f42ee00f70b45f4bbdb61`. Read 1,538,765 source rows and retained 1,537,358 TMDB movie IDs. |
| MovieLens 32M | The verified Kaggle mirror is `liuweiq/movielens-32m-2023-10/versions/2`. The original archive contains 87,585 movie rows, 200,948 users, 32,000,204 ratings and 2,000,072 tags. Notebook 01 retained 32,000,197 ratings. |
| Canonical union | 1,538,596 movies, with 86,346 linked across sources, 1,451,012 TMDB-only and 1,238 MovieLens-only. 1,454,165 catalogue rows have no retained rating. 23,352 movies had base-training collaborative support. |

The project's default TMDB acquisition route is a fallback for independent work. Use the archived CSV digest and stage manifests to recover the reviewed version. A similarly named or newer Kaggle mirror can change IDs and metrics. [Provenance detail](docs/dataset_documentation.md)

## Processing and privacy

Normalize identifiers and deduplicate source rows. Prefer trustworthy TMDB links to join MovieLens entries, use IMDb identifiers only under the checked reconciliation rules, and keep unresolved links as separate catalogue entries. Strip invalid ratings, use deterministic canonical IDs and split interactions in time. Keep unrated and unlinked titles to preserve coverage. Restrict features to data available at the relevant cutoff. [Preparation architecture](docs/architecture.md) · [Temporal protocol](docs/evaluation_protocol.md)

Missing fields, inconsistent external IDs, release-year uncertainty, English-heavy metadata in parts of the snapshot and rating selection bias all affect the ranking. Ratings use anonymized MovieLens identifiers. The reconstructed bundle includes historical training rows and data-derived catalogue and numerical artifacts. Keep those assets and saved candidate-level outputs private.

## Rights and acknowledgment

| Bundle material | Distribution status |
| --- | --- |
| Canonical catalogue, embedding matrix, FAISS and TF-IDF indexes | The exact TMDB-derived source and associated transformation and transfer rights require clearance. |
| Training interactions, matrix factorization arrays and LightGBM ranking models | MovieLens terms apply to eligible transformations. The combined bundle also depends on the cleared scope of the TMDB fields and derivatives. |
| First-stage coefficients, ranking configuration, manifest and artifact hashes | The original implementation and checksum inventory can be published with the source. The combined runtime payload stays in authorized storage. |
| Raw source snapshots and per-query results | Keep with the original authorized inputs and outside public releases. |

The project code uses MIT. MovieLens permits research subject to its conditions and requires the same conditions when redistributing data or transformations. Revenue-bearing use requires prior permission. Check TMDB's applicable terms, source provenance and authority for use and redistribution of its metadata and derived embeddings. A mirror's apparent license alone cannot establish that permission. Keep the combined bundle private until the relevant rights and artifact license are documented.

Credit MovieLens / GroupLens, TMDB and Sentence Transformers. Cite F. Maxwell Harper and Joseph A. Konstan, *The MovieLens Datasets: History and Context*. The encoder's Apache 2.0 license applies to the encoder, with separate conditions for the input corpus and the combined release. [GroupLens terms](https://files.grouplens.org/datasets/movielens/ml-32m-README.html) · [TMDB API terms](https://www.themoviedb.org/api-terms-of-use) · [TMDB attribution](https://developer.themoviedb.org/docs/faq) · [Encoder model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2)
