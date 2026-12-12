# Kaggle execution guide

## Notebook setup and handoff

1. Create four private Kaggle notebooks and import the matching `.ipynb` into each. Each contains editable configuration, a conditional dependency installation cell, and embedded source modules.
2. Open **01 Data preprocessing** in the interactive editor. In the right sidebar choose **Add Input → Datasets**, search for `alanvourch/tmdb-movies-daily-updates` and `liuweiq/movielens-32m-2023-10`, and confirm both sources appear under **Input** before saving. To use the exact versions, run the two KaggleHub commands in the notebook introduction interactively and pin the versions in the sidebar. Record the attached TMDB version with `attached_tmdb_version`. If you cannot attach the MovieLens mirror, enable Internet to use the official fallback. [Dataset terms and fallback details](dataset_documentation.md)
3. For a first run, set `CONFIG["smoke"]` to `True` in all four notebooks. The smoke profile reads the first 3,500 TMDB rows, retains the first 2,500 valid MovieLens movie records, and reads the first 500,000 rating rows, keeping interactions that map to the retained movie IDs. It runs three small MF epochs by default and reduces ranker query and iteration caps. Dataset-dependent language and cross-source results from this profile reflect that limited subset.
4. Set the accelerator from the table below. Enable Internet for uninstalled packages, KaggleHub downloads, and the model download in 02. To work offline in 02 with attached model files, set `encoder_path` to the Hugging Face checkpoint directory with `modules.json` and model/tokenizer files.
5. Choose **Save Version → Save & Run All**. After completion open the version's **Output** tab. Verify the stage directory contains a `manifest.json` with `"status": "complete"`.
6. Open 02 and 03. Use **Add Input → Notebook Output** and search for your saved 01 notebook by owner and title. Select the completed version. After both stages finish, open 04 and repeat for the completed outputs of 01, 02, and 03. Some Kaggle editor versions group Notebook Output under **Notebooks**. Select the previous output version, rather than importing its notebook file as data. [Kaggle notebook input guidance](https://www.kaggle.com/docs/packages)
7. The loader searches `/kaggle/input` recursively and validates the stage, schema, file sizes, SHA-256 and run identity. If multiple versions are mounted, set `input_overrides` for the stage to its mounted directory. As a fallback, set `notebook_outputs` in the config, for example `{"01_preprocessing": "your-user/your-notebook-slug/versions/1"}`. Run the download interactively first so Kaggle can register the selected notebook version before **Save & Run All**. [KaggleHub notebook outputs](https://github.com/Kaggle/kagglehub#download-notebook-output)
8. For full runs, set `smoke=False` in all four notebooks. Repeat the sequence with the new full preprocessing output and matching downstream versions. Verify that the reports and manifests show the intended input versions, parameters, and actual processed counts.
9. Download the saved stage folders from each **Output** tab. For outputs under the configured ZIP threshold with sufficient free disk, a companion ZIP appears at `/kaggle/working/<stage>.zip`. Use the stage folders for notebook attachment. For skipped ZIPs, download the files directly or use the notebook-output downloader. Keep restricted datasets and derived artifacts private while clearing reuse rights.

### Recover a failed saved run

If the log says `New Datasets cannot be attached in non-interactive sessions`, open the notebook in **Edit** mode and attach the dataset named in the error. Verify the dataset and version in the **Input** sidebar. If the sidebar shows the correct input but the file is missing, use the file's **Copy file path** action and set `tmdb_csv` to that exact path. Start a new **Save & Run All** version after correcting the inputs. Kaggle executes that version in a fresh session using its saved attachments. [Kaggle notebook documentation](https://www.kaggle.com/docs/notebooks), [Kaggle attachment rules](https://www.kaggle.com/docs/packages)

## Full-run resource estimates

These are planning estimates, pending measurements on your Kaggle session. CPU allocation, source version, cache misses, and GPU model affect times. Disk is incremental working space and saved outputs for the stage, excluding Kaggle's attached read-only inputs.

| Notebook | Accelerator | Estimated runtime | Estimated peak host RAM | Estimated writable disk |
| --- | --- | --- | --- | --- |
| 01 Preprocessing | CPU | 15–60 min | 6–13 GiB | 1–4 GiB, including optional official-source cache |
| 02 Content | T4, P100 or equivalent GPU | 1.5–6 h | 7–14 GiB | 5–8 GiB, including model cache and FAISS |
| 03 MF | T4, P100 or equivalent GPU | 45 min–4 h | 3–8 GiB | 0.2–0.8 GiB, including optimizer resume state |
| 04 LambdaRank | CPU | 20–100 min | 5–12 GiB | Under 1 GiB for saved models and metrics |

The content stage uses a single GPU. It uses half-precision encoder weights on GPU, converts embeddings to normalized float32, and keeps FAISS on CPU. MF uses BF16 interactions where supported and FP32 on GPUs without BF16. All heavy paths print progress. Manifests record elapsed time and process memory, and the MF report records peak GPU allocation. Notebook 02 commits each embedding chunk before advancing its progress file. Notebook 03 saves the current optimizer state at epoch boundaries and the best checkpoint in the stage folder. Rerun in the same workspace to resume. A new Kaggle session needs the previous embedding file and progress JSON or the MF resume file and best weights restored to their original working paths. Set `resume=False` to reset a fit. When tuning, reduce `encode_batch_size` for GPU memory or `ivf_train_rows`, `ivf_lists`, and `tfidf_features` for CPU resource limits, then record the changes in the manifest. Increase `ivf_probes` if candidate recall warrants it.

## Output files

| Stage | Files |
| --- | --- |
| `01_preprocessing` | `catalogue.parquet`, `tmdb_id_map.parquet`, `movielens_id_map.parquet`, `base_train.parquet`, `base_dev.parquet`, `rank_train.parquet`, `validation.parquet`, `test.parquet`, `preprocessing_report.json` |
| `02_content` | `embeddings.npy`, `embedding_movie_ids.npy`, `embedding_progress.json`, `semantic.faiss`, `tfidf.npz`, `encoder_config.json`, `content_metrics.json`, `content_comparison.png`, `multilingual_examples.json` |
| `03_mf` | `mf_best.pt`, `mf_factors.npz` with learned weights, biases, IDs, and popularity counts, `mf_history.json`, `mf_metrics.json`, `training_curves.png`, `mf_comparison.png`. The working root also holds `.mf_resume.pt` when resume is enabled. |
| `04_hybrid` | `movie_lightgbm.txt`, `personal_lightgbm.txt`, mode-specific ablation models, feature schemas, importance and comparison plots, `ranking_config.json`, `hybrid_metrics.json`, `cross_dataset_examples.json` |

Every stage includes `manifest.json`. The optional ZIP includes its stage manifest. An in-progress or failed stage writes the corresponding status and cannot be consumed as a completed input.
