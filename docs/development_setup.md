# Python development

Use Python 3.13, Git and the CPU PyTorch package index. Use one Python environment for the standalone package and a separate research environment for the original notebook dependencies. Linux needs the system OpenMP library for LightGBM.

```bash
python -m venv .venv
# Activate .venv using your shell.
python -m pip install --index-url https://download.pytorch.org/whl/cpu 'torch==2.11.0+cpu'
python -m pip install '.[test,hub]'
python -m pip check
python -m pytest -q
python -m ruff check cinematch scripts benchmarks tests/test_cinematch.py
python -m ruff format --check cinematch scripts benchmarks tests/test_cinematch.py
```

PowerShell users can invoke `.venv\Scripts\python.exe` directly. The ordinary CI suite compiles the original notebooks, validates synthetic manifests, runs the synthetic ML stages and tests the public package. CI does not need the private model payload. Preserve the original files under `src`, `notebooks`, `configs`, `requirements.txt` and the notebook builder. The reviewed model checks their relevant source signatures.

The [separate full replay](deployment_preparation.md#local-cpu-release) needs the exact Notebook 08 archive and upstream Notebook 01–07 outputs. Run only one full model process at a time on a 16 GB laptop. Consider a clean wheel install before a publication candidate.

```bash
python -m pip wheel --no-deps --wheel-dir artifacts/wheels .
```

The archived version can be recovered via [the full-stack tag](https://github.com/nandan075/Movie_recommender/tree/fullstack-archive-v0.4).
