# Private artifact contract

The standalone validation notebook writes `08_final_models/` and `08_final_models.zip`. Its writer computes sizes and SHA-256 digests, reads back every ZIP entry, compares the archived manifest and publishes only after verification. A matching completed run is verified again on reuse. Use a fresh work directory after an interrupted publication.

The ZIP includes the following groups.

| Files | Purpose |
| --- | --- |
| `manifest.json`, `assembly.json` | Version, preprocessing identity, seven input manifest hashes, schema versions, implementation digests, software inventory, selection and exact file plan |
| `model_config.json`, `movie_first_stage.json`, `feature_schema.json` | Ordered features, first-stage parameters, encoder, retrieval, quota, fallback and ranker settings |
| `validation.json`, `heldout.json`, `evaluation_summary.json` | Control and candidate metrics, selected results and paired intervals |
| Four query Parquet files | Per-query recommendations, timing, strategy, score and cold-target measurements |
| `functional.json`, `index_probe.json`, `regression.json`, `latency.json`, `engineering_report.md` | Availability checks, filtered index versus exact cold reference, control replay and review |

The [runtime inventory](release_artifacts.json) records the 19 approved files with sizes and SHA-256 hashes. Keep training outputs, checkpoint files, experimental rankers and raw per-query evidence in private stage archives. The two required Notebook 07 ranker names are byte-identical and retained because the approved manifest and implementation refer to both.

## Assembly inputs

The full release retains the original directory names below. The CLI checks each contributing manifest against the validation hashes and verifies all copied bytes. The validator also needs 05 for provenance. Its runtime settings are saved in the release. No 05 model is served.

| Source | Required runtime data |
| --- | --- |
| 01 | Catalogue, preprocessing windows and base training interactions used to reconstruct the original co-occurrence matrix |
| 02 | Embeddings and row IDs, semantic FAISS index, TF-IDF matrix used by the existing shared loader |
| 03 | `mf_factors.npz` including popularity and user/item weights |
| 04 | `personal_lightgbm.txt` |
| 06 | Canonical keys, retrieval settings and any non-attached selected index and row IDs |
| 07 | `movie_selected_ranker.txt`, `movie_stage2_500.txt`, `frozen_selection.json`, `retrieval_and_mappings.json` |

The two small movie ranker files must be byte-identical. The linear coefficients and intercept are also stored in the runtime config. Keep the matching repository implementation and `requirements.txt` alongside the release. The loader compares normalized source digests, file hashes, schema order, IDs and index dimensions. Smoke bundles require explicit test opt-in both at assembly and loading. The final manifest retains validation provenance and replaces the ZIP inventory with the assembled file list.

Only use trusted private releases. Hashes detect changes relative to a trusted manifest. Keep a separate record of the reviewed manifest digest. Do not publish raw histories, model factors or per-query records.
