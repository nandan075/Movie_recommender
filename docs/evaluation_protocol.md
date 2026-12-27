# Evaluation protocol

## Temporal split

Ratings are sorted by Unix timestamp. Repeated user–canonical-movie entries keep the first accepted event. Timestamp ties stay together in the later window. The default cumulative cutoffs are 60%, 70%, 85%, and 92.5%. Actual dates and sizes appear in the preprocessing report.

| Window | Role |
| --- | --- |
| `base_train` | Fit matrix factorization and rating-bias baseline. Count popularity. Compute lexical IDF from known prior releases and undated movies. |
| `base_dev` | Select the MF checkpoint by warm-rating RMSE. Supplies past observed user history when training the rankers. |
| `rank_train` | Define ranker labels from future positive interactions relative to the first two windows. |
| `validation` | Select the recommended ranker or baseline per mode using NDCG@10. |
| `test` | Measure held-out retrieval and ranking. |

Labels are ratings of at least 4 stars by default. A personalized query groups one user's liked targets from a window, using prior history only. A movie query aggregates later likes by anchor from users who previously liked that anchor. Both validation and test use history frozen through `rank_train`. Known films released after a query cutoff are excluded from both labels and candidates. Undated titles remain eligible and MovieLens year-only releases use January 1 as an approximation. TMDB is a current metadata snapshot. Historical availability for textual fields other than release dates is unknown, so the benchmark is retrospective and cannot establish point-in-time accuracy for current metadata. Current TMDB/IMDb popularity, votes, and ratings are omitted from fitting and temporal evaluation.

MF weights and popularity never see ranker training labels. Early validation for MF comes from `base_dev`, before `rank_train`. MovieLens tags strictly precede the end of the base fitting interval. Pretrained MiniLM inference does not use interaction labels. The same frozen base features and train-derived popularity apply to both LightGBM modes. The LightGBM iteration count is fixed by configuration.

## Queries, candidates and metrics

Full training uses all valid ratings in the relevant base windows. To bound evaluation and CPU ranking work, the notebook samples at most 16,000 users per target window, then at most 2,500 queries per mode with a fixed seed. This also bounds construction of historical co-interaction labels for movie queries. Smoke mode reduces those limits further. Query counts and retained training groups are reported.

- Notebook 02 compares independent Sentence-BERT and sparse TF-IDF top-K retrieval on identical movie queries. Notebook 03 compares personalized MF, popularity, and regularized rating-bias retrieval on identical personal queries. Rating prediction includes warm-only and all-row RMSE and MAE, with training-mean and bias references.
- Notebook 04 scores the same eligible candidate union with popularity, TF-IDF, Sentence-BERT, MF, weighted fusion, and LightGBM. TF-IDF is a comparator on the shared pool here. Its independent retrieval is measured in Notebook 02. Training groups with no retrieved positive or no unlabeled item contribute no LambdaRank pairs. No held-out target is forced into the pool.
- Precision, recall, binary NDCG, hit rate, and reciprocal rank are averaged per query at K = 5, 10 and 20. Precision keeps denominator K for shorter lists. End-to-end recall uses the full relevant set, including retrieval misses. Candidate recall is reported independently. Latency p50/p95 covers single-request processing for the reported path. Candidate and shared feature construction are included in hybrid comparison latency.
- Catalogue coverage is unique retrieved IDs divided by the full catalogue size. India coverage uses the production-country flag and reports both catalogue coverage and recommendation-slot share. Language slot counts use original language. Diversity is mean pairwise genre Jaccard distance for ranked pairs with both genre fields present.
- Cold anchor and target slices are defined by missing `base_train` item vectors. The unknown-user slice uses users without a trained user vector. Slice sizes accompany their scores. Catalogue-only examples measure retrieval reachability and are separate from the quantitative MovieLens benchmark.
- Ablations refit using the same candidate groups after removing semantic, collaborative, or pair/availability metadata features. Baseline retrieval remains fixed. Validation determines the recommended approach. The test compares all fixed approaches, including ablations, and LightGBM gain plots describe the fitted models.

MovieLens has selective exposure. Unobserved items serve as negative candidates for training, and a missing interaction does not establish dislike. The benchmark provides limited direct evidence of relevance for unrated and TMDB-only films. Cross-source examples record which opposite-source items entered retrieval and which titles reached the final list. Ranking quality across individual low-resource languages requires stronger labels.
