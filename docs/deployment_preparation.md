# Deployment preparation

See [Docker verification](phase1_docker_verification.md) for the CPU image, read-only mounts and isolated container replay. The offline replay and online API must run sequentially on the 16 GB laptop.

## Local CPU release

The reviewed export is already available. Keep the Kaggle steps below for provenance. Use the exact original exports in one directory. The [completion report](phase1_completion_report.md#c-model-verification) lists required payloads, versions and unresolved checks. Extract 01 for import. Preserve manifest bytes. A stage folder takes precedence over its ZIP. Avoid duplicate nested folders.

From PowerShell in the repository root with Python 3.13 and the service environment from [setup](development_setup.md), run each step only after its predecessor succeeds.

```powershell
$env:KAGGLE_INPUT_DIR = "$HOME\Downloads"
if (Test-Path artifacts\inputs08\08_final_models.zip) { $env:KAGGLE_INPUT_DIR = "$PWD\artifacts\inputs08" }
.\.venv\Scripts\python.exe -m scripts.release08 reference
.\.venv\Scripts\python.exe -m scripts.release08 check
python -m venv artifacts\cpu-env
.\artifacts\cpu-env\Scripts\python.exe -m pip install -r ml-service\requirements.txt -r ml-service\engine.txt
$env:ARTIFACT_DIR = "$PWD\artifacts\final"
$env:OMP_NUM_THREADS = "4"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MKL_NUM_THREADS = "1"
.\artifacts\cpu-env\Scripts\python.exe -m scripts.release08 assemble
.\artifacts\cpu-env\Scripts\python.exe -m scripts.release08 replay
```

The first command audits the saved 08 rankings without an engine. The second checks upstream manifest hashes and runtime payloads. Set KAGGLE_INPUT_DIR before both commands if the inputs are elsewhere. The release CLI also accepts `--inputs` and `--dest` and reads process variables directly. Assembly requires a fresh directory. If Compose already created an empty bind mount at this path, choose a new name and set ARTIFACT_DIR accordingly. The reference and replay actions are read-only with respect to the release. Skip assembly if verifying an existing release. The replay checks exact IDs and order, numeric tolerances and fingerprints, and requires the historical Notebook 01 splits. Keep the engine stopped during replay on a 16 GB laptop. Avoid simultaneous heavy workloads and monitor free memory. See [startup and HTTP checks](phase1_completion_report.md#j-final-verdict-and-independent-verification).

## Historical validation on Kaggle

1. Import [08_final_model_validation.ipynb](../notebooks/08_final_model_validation.ipynb) into a private Kaggle notebook. Choose CPU.
2. Under **Add Input → Notebook Output**, attach `01_preprocessing`, `02_content`, `03_mf`, `04_hybrid`, `05_optimization`, `06_optimization` and `07_ranking_optimization`. Use the exact saved versions referenced by 07. Include complete output folders with each manifest. A single flat stage ZIP named after the stage also works. Prefer mounted folders for large inputs.
3. Use the default full configuration, `smoke=False`. Internet is only needed if the dependency cell must install missing packages. No model downloads or retraining are part of validation. For a small preliminary check, set `smoke=True` and use a separate workspace.
4. Use **Save Version → Save & Run All**. Check both control replays, completion and the verified ZIP message. Download `/kaggle/working/08_final_models.zip`. Retain the exact source outputs for local assembly. No raw dataset attachments are needed.
5. Submit the ZIP for review before assembly. Validate raw metrics, cold coverage, latency, selected policies and functional checks. Hold deployment if regressions or excessive latency are present.

Allow roughly 10–30 minutes on four CPU threads, 14–24 GiB of RAM and 1–2 GiB of working space with mounted inputs. These are estimates. ZIP-only inputs require extra disk for their entire uncompressed contents. Loading the 1.54-million-row catalogue, hashing inputs and replaying requests are the main costs. Final local storage is specified by `assembly.json` and requires several GiB beyond the retained input files.

## Underlying assembly utility

Use a matching Python 3.13 environment in the repository root. Keep a separate input directory containing the named source folders or ZIPs in the [manifest guide](artifact_manifest.md). A folder and its ZIP may coexist. The folder takes precedence.

```powershell
python -m pip install -r requirements.txt
python -m src.inference.artifacts artifacts/inputs artifacts/08_final_models.zip artifacts/final
python -m pytest -q
```

The destination must be new. Preserve previous versions for rollback. Verify the full bundle and replay sample requests using the [Python API](inference_api.md). The local suite uses synthetic models. Full release checks are separate.

## Service boundary

The [FastAPI adapter](../ml-service/app/main.py) initializes one engine during lifespan startup. The deployment pin checks the assembled manifest before the engine validates every payload, feature schema, runtime source and mapping. Read-only mapped embeddings and a single worker limit duplication. Public ranking calls serialize access to the shared FAISS settings. NestJS verifies catalogue fingerprints, enriches results in one batched lookup and returns ordered movie views. The browser submits an ephemeral preview history. Keep inference internal and avoid logging histories or exposing training user identifiers.

## Use and distribution

Keep artifacts private pending rights review. Check [MovieLens 32M usage conditions](https://files.grouplens.org/datasets/movielens/ml-32m-README.html) for research use, attribution, redistribution and prior commercial permission. Check [TMDB terms](https://www.themoviedb.org/api-terms-of-use) and [attribution guidance](https://developer.themoviedb.org/docs/faq) for the specific data source and application, including model use. The [MiniLM model card](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) identifies Apache 2.0. Retain applicable notices and review data rights independently. See [dataset provenance](dataset_documentation.md).
