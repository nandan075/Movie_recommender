# Notebook 07 · Ranking diagnostics and experiment protocol

## What changed in Notebook 06

I verified the 04–06 archives and aggregated the 35,000 query records in 06. The original 04 movie and personal NDCG@10 scores were 0.06826 and 0.21413. The 05 scores were 0.07346 and 0.21267. The 06 challengers achieved 0.06862 and 0.21438. Validation selected 04 for movies and 06 for personalized recommendations. The comparison here explicitly loads the two **challenger** files for a true 06 replay.

Moving to 1,000 candidates raised oracle NDCG@10 to 0.68650 and 0.83936. The rankers realized about 10% and 26% of those aggregate ceilings. Movie recall@10 fell from 0.00836 to 0.00804. Among 2,500 personal test queries, 1,850 had zero prior interactions and 2,261 lacked trained factors. Global popularity strongly affects this evaluation. With the same 04 movie pool, the original 05 ranker reached 0.07647 at roughly 186 ms P95. Legacy feature generation consumed about 175 ms at P95.

The selected 06 portfolios route most traffic through popularity, co-occurrence and conditioned popularity. They omit the independent semantic route. The 06 training code could take the highest retrieval positions as hard negatives even when fixed quotas delivered source blocks. A row near the beginning of such a block represents source order as well as relevance. Movie queries pool subsequent likes from many users, so the labels reward broad exposure. Historical TMDB metadata remains a snapshot. Cold-target NDCG@10 of zero cannot by itself distinguish a retrieval miss from low ranking scores.

## Development diagnostics and equivalence

Use the frozen historical queries and 06 retrieval specifications. Compare naturally retrieved training and validation positives, native 04–06 feature distributions, source-specific relevance, candidate budgets, cold-target attrition, score and rank quantiles. All development summaries precede held-out scoring. Probe counts and actual cohort sizes accompany the results.

The optimized 05 path preserves original full metadata sets, sparse text and genre rankings, term normalization and source depth. It shares co-occurrence work and uses cached canonical tokens, vectorized intersections and direct array prediction. Validation checks exact source IDs, ordered model columns, missingness, top 20 and NDCG@10, with absolute and relative numerical tolerances of 1e-6. Ties use original popularity and ID rules. Failed checks exclude the optimized replay. These checks cover a sample. Broad lexical posting lists may still dominate runtime.

## Training and shortlist experiments

Each mode starts with natural 06 groups. Compare nine sampling strategies with two caps on unlabeled rows. The frozen 04 scorer supplies one difficult-negative heuristic on training data. It saw that training window, so this arm measures in-sample mining. Eligible missed positives are added only in an isolated training ablation. Missing-score indicators, masked training rows, content-only reordering within cold slots, distribution-aligned groups and feature ablations probe where ranking fails. The overview score is binary token cosine. Franchise IDs are absent from the frozen catalogue.

The training_pool04 trial changes only the training candidate pool to 04, with identical source lookups, ranker settings and 06 validation pools. The injection trial randomly interleaves missed targets with the original candidates. Their source signals may still reveal selection bias. Both arms are diagnostic only.

Use binary labels, early stopping, LambdaRank truncation variants, rank_xendcg and bounded seeded tuning. Compare weighted, RRF, history, ridge and small LightGBM first stages. Learned first stages produce query-disjoint three-fold training shortlists. The final first stage is refit on training queries. The second stage sees only the shortlist, with relative semantic scores recomputed at that depth. Measure retention and lost positives at each size. Only shortlisted finalists advance to the held-out comparison.

## Validation selection and timing

The 04/04 control remains the default. Pair names give retrieval first and ranking second. The selection rule checks both functional coverage and the paired validation interval against 04, prioritizes direct P95 at most 90 ms and enforces a 120 ms maximum. A quality leader can exceed that limit. An unchanged fallback for unseeded users is scored as a nonpersonalized baseline. Input history, models and indexes are resident. Direct timings include required retrieval, feature construction, inference and sorting. Network, remote database and offline history-loading costs are excluded. Cache-miss and warm-cache timings are separate. RSS sampling can miss short spikes.

## Held-out analysis and reproducibility

Both choices are saved before test queries load. The full evaluation uses the original test cohorts. Saved Notebook 06 measurements are references. New scores and latency are evaluated locally in the run. Paired query bootstrap intervals follow 06. Two-sided sign tests omit ties. Intervals are exploratory under multiple comparisons. Movie queries can share users, and the aggregated labels lack user memberships for cluster resampling. Segment intervals use approximate normal errors for groups of at least 30. Functional examples provide catalogue reachability where ground truth is unavailable. A checkpoint restores a completed mode only with matching source manifests, settings, software and code. Final files are verified inside the ZIP before completion.
