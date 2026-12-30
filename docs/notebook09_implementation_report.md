# Notebook 09 · Cold-start ranking and shortlisting

[Standalone notebook](../notebooks/09_cold_start_optimization.ipynb) · [Inference API](inference_api.md) · [08 assembly](deployment_preparation.md)

**Status** — The supplied full Kaggle output reports `complete` with `smoke=false`. All 18 listed files match their saved sizes and SHA-256 values. Its manifest SHA-256 is `3fed829c4e318b6ac520f231f264194545dfef97fecb1a7bbdaced4e8da0d6de`. Both policies retained `baseline08`. The held-out movie and personalized NDCG@10 values were 0.075294 and 0.214135, with no relevant cold hits in the top ten. Independent confirmation on fresh data remains pending. The standalone package loads Notebook 08.

## What failed in Notebook 08

The reviewed full archive has manifest SHA-256 `a062e5f2190712c2395de3151cdc3f3d6e81d5679f1fd121c36dfc0fca27e1ad`. These are its historical measurements for 2,500 queries per mode.

| Policy | NDCG@10 | Candidate recall | Median / P95 ms | Relevant cold items retrieved / shortlisted / top ten | Cold targets |
| --- | ---: | ---: | ---: | ---: | ---: |
| Movie, 07 rollback | 0.075294 | 25.86% | 16.28 / 21.37 | 0 / 0 / 0 | 66,105 |
| Personal, sparse_0 | 0.214135 | 17.13% | 0.32 / 20.58 | 20 / 20 / 0 | 33,027 |

The 420-query movie validation cohort reveals two separate failure points. On the 138 queries routed to content alone, NDCG@10 fell from 0.075925 to 0.019768 (about 74%). All four alternatives used that same fallback. Among the other 282 queries, semantic reserves of 5%, 10% and 20% retrieved 19, 33 and 57 relevant cold pairs. None survived the first-stage cut. The apparent 11 cold hits in each alternative came from the fallback. Compare matching query IDs within each route to avoid attributing those hits to the reserve.

The selected 1,000-item hybrid pool combines popularity, co-occurrence and popular genre/language candidates using weighted reciprocal rank fusion. It has no dedicated semantic channel in the frozen configuration. The first stage uses a linear prediction on retrieval and interaction features, with missing values filled by the frozen implementation. A movie with no interactions lacks support from these sources. LightGBM only sees the 500 shortlisted items. Even a strong final model cannot recover items discarded earlier. The 08 semantic index probe filled every requested reserve, so investigate the scoring stages before adding an index. For personal requests the 20 relevant cold pairs survived to scoring. The new traces show the model scores, missing features and final positions needed to diagnose those losses. A specific causal feature has yet to be established.

**Item cold-start** means zero base-training ratings, even if an item later gets reviews. Sparse items have one to four, and supported items have five or more. **User cold-start** concerns available history. The same returning user can have cold targets. Notebook 08 served 1,850 of 2,500 personal test queries with the popularity shortcut. Notebook 09 retains that route for requests with no positive anchor and insufficient user-factor support. Favorites, preferences and popularity onboarding also get independent functional probes.

## Run on Kaggle

1. Import the notebook into a fresh private Kaggle session. Choose **CPU / no accelerator**, preferably four threads and at least 24 GiB RAM. Select a current Python image with PyTorch 2.6+ and CPU FAISS. The dependency cell checks installed versions and may need internet for missing packages. No encoder download, raw dataset or repository checkout is required.
2. Under **Add Input → Notebook Output**, attach the same saved versions of 01–07 used by the reviewed 08 run, then attach that 08 run. Prefer the complete named folders. Alternatively supply each listed archive with files at its root or under the stage name.

| Output folder | ZIP alternative | Key contents |
| --- | --- | --- |
| `01_preprocessing/` | `01_preprocessing.zip` | Catalogue, movie maps, report and five chronological splits |
| `02_content/` | `02_content.zip` | Embeddings, movie IDs, TF-IDF and FAISS |
| `03_mf/` | `03_mf.zip` | Factor arrays and support counts |
| `04_hybrid/` | `04_hybrid.zip` | Personalized LightGBM |
| `05_optimization/` | `05_optimization.zip` | Configuration and input provenance |
| `06_optimization/` | `06_optimization.zip` | Canonical map, retrieval configuration and selected index files if applicable |
| `07_ranking_optimization/` | `07_ranking_optimization.zip` | Frozen model selection, retrieval mappings and rankers |
| `08_final_models/` | `08_final_models.zip` | Verified model configuration, assembly plan, reference queries and diagnostics |

Every stage needs `manifest.json` plus **all** files it lists. For example, `/kaggle/input/<mount>/01_preprocessing/manifest.json` sits beside `catalogue.parquet`. A matching folder takes precedence over its ZIP. Resolve duplicate mounts in the first configuration cell.

```python
CONFIG["input_overrides"] = {
    "01_preprocessing": "/kaggle/input/<mount>/01_preprocessing",
    "08_final_models": "/kaggle/input/<other-mount>/08_final_models.zip",
}
```

3. For a short check set `CONFIG["smoke"] = True` and choose a different `work_root`. Smoke uses at most 24 queries per split and mode, 30 training queries per mode and 60 bootstrap draws. Full input verification and engine loading still apply. Smoke runs cannot promote a challenger.
4. For the experiment leave `smoke=False`, seed 42, and use **Save Version → Save & Run All**. The supplied run recorded 640.82 seconds of stage execution. Allow extra time for a fresh environment and plan for 1–3 GiB of incremental working space with mounted folders. ZIP-only inputs also require room for every decompressed stage. The baseline assembly plan alone represents about 5.14 GiB. Prefer folders to avoid exhausting disk. An identical completed run is verified and reused. Choose a new work directory after changing inputs or settings.
5. Download the executed notebook and `/kaggle/working/09_cold_start_optimization.zip` for independent verification. Keep the underlying source outputs private and available for model assembly.

## Experiment design

All routes start from the verified 08 bundle inputs. The experiment module is separate so the earlier source hashes and public interfaces stay valid. A semantic search may add up to 50 eligible cold candidates to the current pool. Preserve first occurrence on duplicate IDs. This increases the movie candidate budget to at most 1,050, so use the retrieval-only ablation when attributing gains. Shortlist quotas never reserve final ranks.

| Scope | Names | Comparison |
| --- | --- | --- |
| Movie | `baseline08`, `retrieval_only` | Frozen 07 ranking and expanded retrieval with the old scorer |
| Movie | `protected`, `quota10`, `short300`, `short700` | Protect up to 25 semantic cold items in 500 slots. Change quota to 10 or size to 300 or 700, one factor at a time |
| Movie | `separate`, `adaptive` | Fill warm and cold pools independently with backfill, or protect 50 for weak anchors and 12 otherwise |
| Movie | `rank`, `normalized` | Combine first-stage and semantic scores using ranks or per-query min–max scaling |
| Personal | `baseline08`, `expanded` | Preserve sparse_0 or expand the pool for anchored users. Score all candidates |
| Both | `semantic`, `metadata`, `calibrated` | Isolate cosine, metadata and interaction-dependent scoring |
| Both | `confidence`, `soft`, `query`, `conservative` | Compare score margins, fixed blending, anchor-dependent blending and metadata-gated fallback |
| Both | `learned` | Compare the existing ranker with a bounded pointwise LightGBM challenger |
| Both | `fast_original`, `fast_calibrated`, `fast_learned` | Cap reserve IVF probes at eight, restore index settings and use a 300-item movie shortlist |

The grid has at most 21 movie policies and 13 personal policies, including controls. A training skip excludes both learned variants for that mode. Compare fast movie scoring to `short300` to isolate the probe budget. Use `protected` and `expanded` as the scoring controls. The fast variants trade search depth for speed.

### Scoring intuition

For rank fusion, use one-based rank and sum `0.55/(60+r_stage) + 0.45/(60+r_semantic)`. For normalized fusion use the same weights on `(x−min)/(max−min)`, with 0.5 for constant lists. Ranks ignore score gaps. Normalization preserves gaps but reacts to outliers.

For candidate evidence use `sum(w_i x_i for observed i) / sum(w_i for observed i)`. Missing collaborative estimates contribute to neither sum. Content evidence combines shifted embedding cosine, genre and keyword Jaccard, binary word cosine for overviews, language match and `exp(−year_gap/12)`. Weights are 0.52, 0.15, 0.12, 0.10, 0.06 and 0.05. Combine that evidence with available factor similarity, predicted rating and a small normalized log-count prior. Each collaborative signal weighs 0.15 for sparse items and 0.55 otherwise. The popularity term weighs 0.06 and is omitted for cold items.

The calibrated blend gives the original model weight 1 for supported items, 0.7 for sparse items and zero for cold items. Soft blending uses 0.72 throughout. The confidence route preserves the original ranking if the first-to-eleventh score gap exceeds a quarter of its range. Conservative blending requires weak anchors and overview support. These are prespecified heuristics, not calibrated probabilities.

### Lightweight challenger and leakage boundaries

First measure the old LightGBM on expanded or protected shortlists. Skip fitting when every relevant cold shortlist item already reaches the top ten with nonzero support, or no mixed training groups exist. Otherwise fit a separate binary LightGBM per mode using up to 600 `rank_train` queries, positive labels from that window and history through `base_dev`. Include all naturally retrieved positives and at most 100 sampled unlabeled examples per query. Simulate missing item support on a seeded 25% of warm rows by masking CF and rating, clearing factor and popularity information and recomputing the blend. Retrieval context remains, so simulation only approximates real cold items.

Use 45 rounds, 12 leaves, learning rate 0.07 and one deterministic CPU thread. Include content, support, availability, source and missingness features. Movie retrieval order is informative. The personal union is ID-sorted, so that rank stays missing. Exclude existing ranker predictions from fitting on their training period. At inference blend normalized challenger and frozen predictions 60/40. Unobserved items are imperfect negative labels. Results must be checked on naturally retrieved candidates.

## Evaluation and release decision

Notebook 01 maps MovieLens aliases onto canonical rows, rejecting conflicting source links. The runtime checks ordered catalogue keys against 06, embedding IDs against 02 and feature schemas against 08. The audit checks external maps, factor counts recomputed from base training, FAISS row coverage and split metadata. It scans timestamp, ID and rating columns in batches of 131,072. Unknown release dates follow the older eligibility convention and are counted. Current metadata can reflect later edits, and matching IDs alone cannot establish historical metadata accuracy.

Use the same positive threshold (rating at least four), release cutoff, seen exclusions and canonical IDs as 08. Movie labels are future likes by users who previously liked an anchor. Personal labels are future likes by that user. History through `rank_train` stays fixed for both windows. Labels never enter the runtime scoring features. MovieLens supplies judgments, so TMDB-only availability is primarily a functional check. An empty subgroup has zero queries and no quality estimate. A missing overview defines the incomplete-metadata slice. Returning users include sparse histories of one or two interactions.

1. Verify every stage manifest, upstream fingerprint, model schema and file digest. Abort on an invalid label, mismatch, duplicate or timestamp overlap. Replay both original validation controls first. Compare query IDs, ordered top tens, NDCG, candidate recall and cold target counts with 08. A discrepancy stops comparison and prints the relevant diagnostic.
2. Compare validation policies on the original 420 queries per mode. Count eligible candidates, hits, cold candidates and relevant cold hits at the original pool, additional reserve, deduplicated union, shortlist and final ten. Original pool and reserve can overlap. Personal ranking scores the whole union.
3. Compute query means for NDCG and recall at 5, 10 and 20, precision, hit rate and reciprocal rank at 10, and pool and shortlist recall. Missing results still cost recall. Cold recalls use total relevant cold pairs as denominator. Survival divides shortlisted relevant items by retrieved relevant items. Undefined rates remain null. Coverage uses distinct recommended IDs over catalogue, warm and cold populations. Diversity is mean pairwise genre Jaccard distance where both sets exist. Popularity lift compares mean log(1 + training count) for outputs with that for targets.
4. Draw 1,000 paired query bootstrap samples with replacement. Each resample uses identical indices for both policies and recomputes cold ratios. Require a positive 95% lower bound for both cold shortlist recall and top-ten recall deltas, at least 95% valid draws, passing functional checks and P95 below 30 ms. Movie NDCG and its paired lower bound may lose at most 2% of the control. For personal ranking require no point loss and allow a 0.5% uncertainty margin on the lower bound. These conservative engineering thresholds can reject noisy gains.
5. Among passing candidates prioritize the lower bound for cold top-ten gain, then NDCG and P95. Freeze both validation decisions and hash them before opening test rows. If none pass, retain 08. On the 2,500-query test per mode replay only the control and any frozen challenger. Also require movie NDCG ≥ 0.07378812 and personal NDCG ≥ 0.214134 (rounding tolerance). A failed test blocks promotion. Never switch to a different challenger on test.
6. Review all evidence independently. Prior 07/08 test inspection, reused validation queries, multiple comparisons and shared users across movie queries limit generalization. The bootstrap intervals are descriptive and unadjusted. The five existing windows provide no untouched later period. Obtain later interactions before making an independent confirmation claim.

Latency includes resident retrieval, shortlisting, scoring and top-ten response construction. The no-history shortcut is reported as one retrieval operation. Computing extra ranks through 20, labels, diagnostics, disk I/O, HTTP and database calls is outside this timer. P50, P95, P99 and process RSS include the measurement environment. Compare the before/after distributions on the same hardware. Validation begins with separate reference and existing-model probes, then rotates the remaining policies. Cache and execution order may affect timings.

## Output and inference handoff

| Files inside the ZIP | Evidence |
| --- | --- |
| `manifest.json`, `experiment_config.json`, `data_audit.json` | Checksums, sizes, dependencies, code and upstream fingerprints, configuration, mapping and 08 fallback audit |
| `baseline_metrics.json`, `experiment_results.parquet`, `candidate_stage_diagnostics.parquet` | Reference replay, raw query metrics, cold ranks, stage counts and survival |
| `feature_distributions.parquet`, `training.json` | Per-query warm, cold and relevant-cold feature means, missing counts, model scores and train support |
| `cold_start_metrics.json`, `ablation_results.csv`, `examples.parquet` | Comparisons, paired uncertainty and examples using canonical IDs |
| `movie_validation.png`, `personal_validation.png`, `latency_benchmark.json`, `functional.json` | Trade-offs, timings, memory and functional probes |
| `selected_policy.json`, `heldout_evaluation.json`, `model_assembly_plan.json`, `final_summary.md` | Frozen decisions, review gates and baseline assembly references |

If validation selected a learned policy, the archive includes its small `movie_challenger.txt` or `personal_challenger.txt` for replay. Existing weights remain in their original outputs. The exporter verifies archived hashes and sizes before publication. Keep the ZIP private because query keys can refer to users.

For local assembly follow the [08 instructions](deployment_preparation.md). The research-only `ReviewedEngine.from_artifacts` inherits the base `RecommendationEngine` API. To evaluate a separately approved experiment, pass the extracted 09 directory and approved manifest SHA-256 to `enable_reviewed`. It verifies file identity, implementation, full-run status, matching model version and held-out acceptance. An ordinary load, an unapproved run or `rollback()` uses 08. A failed experimental prediction disables that mode and retries the base path.

## Local verification

Regenerate with `python tools/build_notebooks.py --only 09_cold_start_optimization`. Run `python -m pytest tests -q` with the repository ML dependencies. The fixture uses a deterministic synthetic encoder and 36 movies. The notebook dependency installation cell is skipped in the provisioned test environment.

- Notebook structure validated, 40 code cells compiled and 33 embedded modules checked against source. All 28 inherited source digests matched the full Notebook 08 archive.
- The synthetic run exercised 21 movie and 13 personal configurations including both lightweight challengers. All 96 reference comparisons (24 per mode and split) matched. The run exercised 291 functional probes plus onboarding. The ZIP contained 18 payloads and the manifest. Resume preserved the archive. A corrupted policy failed verification.
- All 35 ML and inference tests passed. Tests cover missing signals, score normalization, quotas, deduplication, pairing, promotion gates, deterministic inference and forced rollback. Three FAISS SWIG deprecation warnings remain.
- The standalone ML validation covers synthetic inference and the private full-model CPU replay through the reviewed Notebook 08 package. See the [evaluation report](model_evaluation.md).

No full 09 run, deployment decision or cold-start gain has been verified. The local results demonstrate wiring, reproducibility and rollback only.
