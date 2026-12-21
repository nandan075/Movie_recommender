# Deployment preparation

## Run validation on Kaggle

1. Import [08_final_model_validation.ipynb](../notebooks/08_final_model_validation.ipynb) into a private Kaggle notebook. Choose CPU.
2. Under **Add Input → Notebook Output**, attach `01_preprocessing`, `02_content`, `03_mf`, `04_hybrid`, `05_optimization`, `06_optimization` and `07_ranking_optimization`. Use the exact saved versions referenced by 07. Include complete output folders with each manifest. A single flat stage ZIP named after the stage also works. Prefer mounted folders for large inputs.
3. Use the default full configuration, `smoke=False`. Internet is only needed if the dependency cell must install missing packages. No model downloads or retraining are part of validation. For a small preliminary check, set `smoke=True` and use a separate workspace.
4. Use **Save Version → Save & Run All**. Check both control replays, completion and the verified ZIP message. Download `/kaggle/working/08_final_models.zip`. Retain the exact source outputs for local assembly. No raw dataset attachments are needed.
5. Submit the ZIP for review before assembly. Validate raw metrics, cold coverage, latency, selected policies and functional checks. Hold deployment if regressions or excessive latency are present.

Allow roughly 10–30 minutes on four CPU threads, 14–24 GiB of RAM and 1–2 GiB of working space with mounted inputs. These are estimates. ZIP-only inputs require extra disk for their entire uncompressed contents. Loading the 1.54-million-row catalogue, hashing inputs and replaying requests are the main costs. Final local storage is specified by `assembly.json` and requires several GiB beyond the retained input files.

## After the full run has been reviewed

Use a matching Python 3.13 environment in the repository root. Keep a separate input directory containing the named source folders or ZIPs in the [manifest guide](artifact_manifest.md). A folder and its ZIP may coexist. The folder takes precedence.

```powershell
python -m pip install -r requirements.txt
python -m src.inference.artifacts artifacts/inputs artifacts/08_final_models.zip artifacts/final
python -m pytest -q
```

The destination must be new. Preserve previous versions for rollback. Verify the full bundle and replay sample requests using the [Python API](inference_api.md). The local suite uses synthetic models. Full release checks are separate.

## Service boundary

Initialize one engine at process startup. Size workers for memory and configure CPU thread limits before starting the process. The engine serializes public ranking calls to protect the shared FAISS search settings. Benchmark concurrent throughput before sizing replicas. A future FastAPI adapter should validate typed inputs, resolve external IDs, map errors, enforce authorization and return readiness only after initialization. NestJS can supply authorized histories and React can render hydrated movie data. Avoid sending original rating records or trained user identifiers to clients. No HTTP, database, backend or UI implementation is included.

## Use and distribution

Keep artifacts private pending rights review. Check [MovieLens 32M usage conditions](https://files.grouplens.org/datasets/movielens/ml-32m-README.html) for research use, attribution, redistribution and prior commercial permission. Check [TMDB terms](https://www.themoviedb.org/api-terms-of-use) and [attribution guidance](https://developer.themoviedb.org/docs/faq) for the specific data source and application, including model use. The [MiniLM model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) identifies Apache 2.0. Retain applicable notices and review data rights independently. See [dataset provenance](dataset_documentation.md).
