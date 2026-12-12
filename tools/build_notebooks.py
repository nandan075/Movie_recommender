"""Regenerate self-contained notebooks from their importable Python sources."""
import json
from pathlib import Path
from pprint import pformat
import textwrap

import nbformat as nb

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/defaults.json").read_text(encoding="utf-8"))
BASE_DEPS = ("numpy", "pandas", "pyarrow", "tqdm", "psutil")
RETRIEVAL_DEPS = ("scipy", "scikit-learn", "faiss-cpu", "matplotlib", "threadpoolctl")
SPECS = dict(zip(
    (line.split(">=")[0].split("==")[0] for line in (ROOT / "requirements.txt").read_text().splitlines()),
    (ROOT / "requirements.txt").read_text().splitlines(),
))
MODULES = ["src.artifacts", "src.data.sources", "src.data.preprocess"]
EVAL = ["src.evaluation.protocol", "src.evaluation.plots", "src.models.content"]
INTRO = {
    "01_preprocessing": """# 01 · Unified catalogue and interaction windows
In the Kaggle editor, use **Add Input → Datasets** to attach
`alanvourch/tmdb-movies-daily-updates` and `liuweiq/movielens-32m-2023-10`.
Confirm both appear under **Input** before **Save & Run All**. Kaggle only allows
new dataset attachments in the interactive editor. To attach and pin the exact
versions below, run these commands in a temporary cell in the interactive editor
and pin the datasets in the Input sidebar before saving.

```python
import kagglehub
kagglehub.dataset_download("alanvourch/tmdb-movies-daily-updates/versions/1090")
kagglehub.dataset_download("liuweiq/movielens-32m-2023-10/versions/2")
```

The loader also supports the official GroupLens archive if MovieLens is unavailable.
It retains original text, missing overviews and movies without ratings. TMDB IDs
are matched through MovieLens links, with an IMDb conflict check where possible.

Ratings use five global chronological windows. Base fitting and its development
window precede the ranker labels. Validation and test follow both. Only MovieLens
tags dated before the end of the base fitting window enter the catalogue text.
The coverage table below reports the actual attached snapshot.""",
    "02_content": """# 02 · Multilingual content retrieval
Attach the complete **01 preprocessing** notebook output. Use a GPU for full runs.
The pinned multilingual MiniLM checkpoint encodes catalogue text with L2
normalization. FAISS retrieves by inner product, which equals cosine for these
vectors. The comparison uses sparse TF-IDF and real historical co-interactions.

This is pretrained inference. Hindi and Marathi are listed in the model card.
Telugu, Tamil, Malayalam, Kannada and Bengali are absent from that list. Their
movies remain eligible, and language examples are qualitative. Increase FAISS
probes to explore the recall–latency tradeoff. Reuse the working path and keep
resume enabled to continue from the last flushed embedding chunk.""",
    "03_mf": """# 03 · Biased matrix factorization
Attach the complete **01 preprocessing** notebook output. Use a GPU for full runs.
The model trains user and item factors, user and item biases, and a global bias on
sparse rating triples. SparseAdam updates touched embedding rows. Adam updates
the global bias. The early-stopping window precedes the training labels for 04.

Test metrics include warm and all-row rating errors and personalized retrieval
against popularity and regularized rating biases. Unknown IDs fall back to the
available biases for rating prediction and item similarity or popularity for
recommendation. Epoch and optimizer state can resume within the same workspace.""",
    "04_hybrid": """# 04 · Candidate retrieval and LambdaRank
Attach the saved outputs of **01 preprocessing**, **02 content**, and **03 MF** from
the same run. CPU is the intended accelerator. Movie queries use one anchor,
and personalized queries use a history of recent likes. Both modes rank the
shared semantic, collaborative and popularity candidate union.

Real later likes supply positive labels. Retrieved unobserved titles supply
unlabeled negatives. Base predictions and popularity are frozen from earlier
timestamps. Missing scores are NaN with availability features. The evaluation
reports candidate recall, shared-pool metrics, cold-start slices, and ablations.
Validation selects the approach per mode. Cross-source examples are qualitative.""",
}
FLOW = {
    "01_preprocessing": """
        from src.data.preprocess import preprocess

        with run_stage(WORK, STAGE, CONFIG) as (path, state):
            report = preprocess(CONFIG, WORK, path, state)

        display(pd.Series({key: count for key, count in report.items() if isinstance(count, (int, float))},
                          name="count"))
        display(pd.Series(report["languages"], name="movies by original language").sort_values(ascending=False))
        display(pd.Series(report["languages"]).reindex(["te", "hi", "ta", "ml", "kn", "bn", "mr"],
                                                       fill_value=0).rename("requested Indian languages"))
        display(pd.DataFrame(report["windows"]).T)
    """,
    "02_content": """
        from src.evaluation.content_run import run_content

        with run_stage(WORK, STAGE, CONFIG) as (path, state):
            processed, origin = upstream("01_preprocessing", PREP)
            state.update(identity=origin["identity"], datasets=origin["datasets"])
            metrics, examples = run_content(processed, path, state, CONFIG)

        display(pd.DataFrame({name: score["top_k"][DEFAULT_K] for name, score in metrics.items()}).T)
        display(examples)
    """,
    "03_mf": """
        from src.evaluation.mf_run import run_mf

        with run_stage(WORK, STAGE, CONFIG) as (path, state):
            processed, origin = upstream("01_preprocessing", PREP)
            state.update(identity=origin["identity"], datasets=origin["datasets"])
            metrics = run_mf(processed, path, state, CONFIG)

        display(pd.DataFrame(metrics["rating_error"]["all"]).T)
        display(pd.DataFrame({name: score["top_k"][DEFAULT_K]
                              for name, score in metrics["personal_ranking"].items()}).T)
    """,
    "04_hybrid": """
        from src.evaluation.hybrid_run import run_hybrid

        with run_stage(WORK, STAGE, CONFIG) as (path, state):
            processed, origin = upstream("01_preprocessing", PREP)
            semantic, encoder_info = upstream("02_content", ("embeddings.npy", "semantic.faiss", "tfidf.npz",
                                                             "embedding_movie_ids.npy", "encoder_config.json"))
            mf, mf_info = upstream("03_mf", ("mf_factors.npz", "mf_metrics.json"))
            require_same_run(origin, encoder_info, mf_info)
            state.update(identity=origin["identity"], datasets=origin["datasets"],
                         upstream_config={"content": encoder_info["config"], "mf": mf_info["config"]})
            metrics, examples = run_hybrid(processed, semantic, mf, path, state, CONFIG)

        for mode, result in metrics.items():
            print(mode, "candidate recall", result["test"]["candidate_recall"],
                  "validation winner", result["recommended_approach"])
            display(pd.DataFrame({name: score["top_k"][str(CONFIG["selection_k"])]
                                  for name, score in result["test"]["approaches"].items()}).T)
        display(examples)
    """,
}
BOOTSTRAP = """
    import sys
    import types
    from importlib.machinery import ModuleSpec

    def install_module(name, source):
        names = name.split(".")
        for depth in range(1, len(names)):
            package_name = ".".join(names[:depth])
            if package_name not in sys.modules:
                package = types.ModuleType(package_name)
                package.__path__ = []
                package.__spec__ = ModuleSpec(package_name, loader=None, is_package=True)
                sys.modules[package_name] = package
                if depth > 1:
                    setattr(sys.modules[".".join(names[:depth - 1])], names[depth - 1], package)
        module = types.ModuleType(name)
        module.__package__, _, short = name.rpartition(".")
        module.__file__ = name.replace(".", "/") + ".py"
        sys.modules[name] = module
        setattr(sys.modules[module.__package__], short, module)
        exec(compile(source, module.__file__, "exec"), module.__dict__)
"""
SETUP = """
    import os
    from pathlib import Path

    import pandas as pd
    from IPython.display import display
    from src.artifacts import SPLITS, find_stage, require_same_run, run_stage, seed_all

    if CONFIG["smoke"]:
        CONFIG.update(SMOKE_OVERRIDES)
    DEFAULT_K = str(min(CONFIG["ks"], key=lambda k: abs(k - 10)))
    WORK = Path(CONFIG["work_root"])
    WORK.mkdir(parents=True, exist_ok=True)
    seed_all(CONFIG["seed"])
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

    PREP = ("catalogue.parquet", "preprocessing_report.json", "movielens_id_map.parquet",
            *(f"{name}.parquet" for name in SPLITS))

    def upstream(stage, required):
        roots = [Path(CONFIG["input_overrides"][stage])] if stage in CONFIG["input_overrides"] else [
            Path(CONFIG["input_root"]), WORK / stage]
        path, info = find_stage(stage, required, roots, CONFIG["notebook_outputs"].get(stage),
                                verify=CONFIG["verify_checksums"])
        if info["identity"].get("smoke") != CONFIG["smoke"]:
            raise ValueError(f"{stage} and this notebook must use the same smoke setting.")
        print(f"{stage} loaded from {path}")
        return path, info
"""


def code(source):
    return nb.v4.new_code_cell(textwrap.dedent(source).strip())


def module_cell(name):
    source = (ROOT / (name.replace(".", "/") + ".py")).read_text(encoding="utf-8")
    assert "'''" not in source, name
    return code(f"install_module({name!r}, r'''\n{source.rstrip()}\n''')")


def dependency_cell(specs):
    return code(f"DEPENDENCIES = {specs!r}\n" + textwrap.dedent("""
        from importlib import metadata
        import subprocess
        import sys
        from packaging.requirements import Requirement

        INSTALL_DEPENDENCIES = True
        to_install = []
        for spec in DEPENDENCIES:
            requirement = Requirement(spec)
            try:
                version = metadata.version(requirement.name)
            except metadata.PackageNotFoundError:
                version = None
            if version is None or not requirement.specifier.contains(version, prereleases=True):
                to_install.append(spec)
        if to_install and INSTALL_DEPENDENCIES:
            subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", *to_install])
        elif to_install:
            raise RuntimeError(f"Missing or incompatible notebook dependencies: {to_install}")
        if STAGE != "01_preprocessing":
            version = metadata.version("torch")
            if not Requirement("torch>=2.6,<3").specifier.contains(version, prereleases=True):
                raise RuntimeError("Select a Kaggle image with PyTorch 2.6+ and its preconfigured CUDA build.")
    """))


def build():
    entries = [
        ("01_preprocessing", "01_data_preprocessing", MODULES, (*BASE_DEPS, "kagglehub")),
        ("02_content", "02_sentence_bert", [*MODULES, *EVAL, "src.evaluation.content_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub", "sentence-transformers", "transformers")),
        ("03_mf", "03_matrix_factorization", [*MODULES, *EVAL, "src.models.factorization", "src.evaluation.mf_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub")),
        ("04_hybrid", "04_hybrid_lightgbm_ranker",
         [*MODULES, *EVAL, "src.models.factorization", "src.ranking.hybrid", "src.evaluation.hybrid_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub", "lightgbm")),
    ]
    directory = ROOT / "notebooks"
    directory.mkdir(exist_ok=True)
    for stage, name, modules, dependencies in entries:
        defaults = dict(CONFIG["common"], **CONFIG[stage])
        smoke = dict(CONFIG["smoke_overrides"]["common"], **CONFIG["smoke_overrides"].get(stage, {}))
        cells = [
            nb.v4.new_markdown_cell(INTRO[stage]),
            code(f"STAGE = {stage!r}\n# Set smoke=True here for a limited integration run.\n"
                 f"CONFIG = {pformat(defaults, sort_dicts=False)}\n"
                 f"SMOKE_OVERRIDES = {pformat(smoke, sort_dicts=False)}"),
            dependency_cell([SPECS[package] for package in dependencies]),
            nb.v4.new_markdown_cell("## Embedded implementation\nThese cells provide the pipeline source for a standalone Kaggle run."),
            code(BOOTSTRAP), *(module_cell(module) for module in modules), code(SETUP),
            nb.v4.new_markdown_cell("## Execute and inspect outputs"),
            code(FLOW[stage]),
        ]
        for index, cell in enumerate(cells):
            cell.id = f"{stage.replace('_', '-')}-{index:02d}"
        workbook = nb.v4.new_notebook(cells=cells, metadata={
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "file_extension": ".py", "mimetype": "text/x-python"},
        })
        nb.validate(workbook)
        nb.write(workbook, directory / f"{name}.ipynb")


if __name__ == "__main__":
    build()
