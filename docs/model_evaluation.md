# Evaluation and release review

## Notebook 08 held-out results

The verified Notebook 08 `evaluation_summary.json` reports 2,500 queries for each selected route. The metrics and latencies below were saved on the original CPU run. The standalone package replay checks the original IDs and ranking order, scores and the saved NDCG and candidate recall. A new process benchmark is reported separately. [Benchmark](inference_benchmark.md)

| Route | NDCG@10 | Recall@10 | Precision@10 | Hit@10 | Candidate recall | Saved P50 / P95 / P99 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Movie `rollback` | 0.075294 | 0.009296 | 0.07336 | 0.3172 | 0.25860 | 16.28 / 21.37 / 25.75 |
| Personal `sparse_0` | 0.214135 | 0.044096 | 0.19888 | 0.6304 | 0.17130 | 0.32 / 20.58 / 22.09 |

The movie route retrieved zero of 66,105 labeled cold target pairs. The personalized route retrieved 20 of 33,027 cold pairs and kept them in its shortlist. Neither returned a relevant cold item in the top ten. Availability of semantic neighbors for a cold anchor is a separate functional behavior.

## Baseline and selection

Notebook 07's two-stage movie candidate used a 1,000-item pool and 500-item shortlist. It improved movie NDCG@10 by 10.30% over the Notebook 04 replay and had an absolute paired 95% interval of +0.00307 to +0.01100. The Notebook 04 personalized baseline reported 0.214135 NDCG@10 and 17.13% pool recall. The Notebook 07 personalized challenger lifted pool recall to 45.98%, but ranked at 0.216242 NDCG@10 with a paired interval spanning zero and a 99.81 ms P95. Notebook 08 retained the validated personalized ranking strategy and selected `sparse_0`, preserving baseline quality.

Notebook 08 selected policies using a 420-query validation cohort per mode and control replays. Its movie reserves needed a cold-retrieval gain, functional checks, at most 120 ms P95 and at most 0.001 absolute loss in all-query and warm-target NDCG. Personal candidates needed to maintain the baseline while meeting latency gates. Decisions were frozen before the held-out queries. None of Notebook 09's candidates reached the promotion gates for top-ten cold relevance and warm ranking.

Notebook 04 isolates semantic, collaborative and metadata signals. Later notebooks compare retrieval policies and shortlist variants. Keep their saved metrics categorized by stage, split and configuration. No new ablation is reported for the package conversion. [Notebook 04](../notebooks/04_hybrid_lightgbm_ranker.ipynb), [Notebook 07 audit](ranking_audit07.md), [Notebook 09 results](notebook09_implementation_report.md)

## Evaluation limits

The labels use positive ratings of at least four, eligibility at the temporal cutoff and exclusion of seen movies. Rank and recall results summarize the frozen queries. Many policies were already evaluated on related cohorts, and observed ratings are affected by selection bias. Aggregate comparisons do not guarantee quality for fresh users or every language slice. [Evaluation protocol](evaluation_protocol.md)
