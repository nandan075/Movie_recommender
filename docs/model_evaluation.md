# Evaluation and release review

## Verified historical controls

Notebook 07 evaluated 2,500 held-out queries per mode. The following values come from the supplied full archives. The 07 movie selection was frozen on validation. The 04 personalized latency in the table comes from its 06 replay.

| Pipeline | NDCG@10 | Candidate recall | P95 ms |
| --- | ---: | ---: | ---: |
| 07 movie two-stage 500 | 0.075294 | 25.86% | 20.54 |
| 04 personalized | 0.214135 | 17.13% | 20.34 |
| 07 personalized challenger | 0.216242 | 45.98% | 99.81 |

Movie NDCG improved 10.30% over the 04 replay, with an absolute paired 95% interval of +0.00307 to +0.01100. The 07 personalized interval against 04 included zero. Personal 04 P95 was 25.33 ms in its original ranker benchmark and 21.16 ms in 07's direct replay. Across the 07 personal cohort 1,850 users had no prior interactions. Notebook 06 personalized candidate recall was 45.98%. The 07 selected pipelines retrieved zero of 66,105 movie and 33,027 personal cold-target pairs. Cold identifies missing base-training support, independent of the test window.

## Notebook 08 procedure

Follow [deployment preparation](deployment_preparation.md). All input manifests, file sizes, checksums, source links and the 07 ranking code are checked before scoring. The same 04 historical query generator uses positive ratings of at least four, eligibility at window start, frozen exclusions and the history windows used by 07. No model is trained.

Use 420 seeded validation queries per mode. Movie reserves are eligible when they improve cold-pair retrieval, pass functional checks, meet the 120 ms hard limit and keep both mean and warm-target NDCG within 0.001 absolute of rollback. This tolerance is an engineering choice. Prefer P95 at most 40 ms, then NDCG and cold hits at retrieval. Otherwise try the conditional route, then rollback. For personalization compare exact 04 with a popularity shortcut and sparse semantic thresholds 0, 1 and 2. Prefer policies matching or exceeding 04 NDCG within 60 ms, then within 120 ms. Retain 04 if none qualify.

Freeze both decisions before building held-out queries. Compare the frozen choice and control on all original queries and require matching control IDs, NDCG and candidate recall against 07 records. No test-based switching. Use 1,000 paired query bootstrap draws. Shared users in movie labels and recurring use of these historical benchmarks limit generalization. A failed comparison warrants review.

Each timed local request includes retrieval, feature generation, ranking, filtering and conversion to structured results. Inputs and indexes are resident. The benchmark excludes history loading, HTTP, JSON encoding, remote storage and concurrency. Report full latency distributions in `latency.json`. The stage and final cold and warm score means average per-query means where available. Cosine and ranker scores use different scales, so inspect individual strategies in the raw records.

Candidate recall is averaged over queries. Cold recall and retention use total pair counts. Cold NDCG excludes queries without labeled cold targets. Null denotes no denominator. Cold exposure, Indian and catalogue coverage measure unique IDs divided by segment size at each stage. Cross-dataset examples and onboarding responses measure availability only.

## Local test summary

The Windows CPU run passed **24 tests in 63.49 seconds**, with three FAISS SWIG deprecation warnings. The fixture has 36 movies and uses deterministic synthetic vectors. Notebook 08 ran in 2.26 seconds and produced 16 verified artifacts plus its manifest. All 33 code cells compiled and dependencies were present. The control top tens matched 28/28 movie and 44/44 personalized queries with zero NDCG or recall error. The assembled fixture replayed both selected policies. Tests covered empty pools, exclusions, input errors, missing features, archive integrity, feature schema mismatch, deterministic loading and offline ingestion. All eight eligible cold rows were found on the five exact-search probes. No validation cold relevance gain was established on this fixture.

Notebook 08 selected movie `rollback` and personal `sparse_0`. The [integration report](phase1_completion_report.md#c-model-verification) gives the full held-out metrics and Notebook 09 replay evidence. The local CPU replay matched all 5,000 selected rankings and passed score and metric tolerances. Deployment remains subject to review.
