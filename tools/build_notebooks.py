"""Regenerate self-contained notebooks from their importable Python sources."""
import argparse
import hashlib
import json
import textwrap
from pathlib import Path
from pprint import pformat

import nbformat as nb

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "configs/defaults.json").read_text(encoding="utf-8"))
BASE_DEPS = ("numpy", "pandas", "pyarrow", "tqdm", "psutil")
RETRIEVAL_DEPS = ("scipy", "scikit-learn", "faiss-cpu", "matplotlib", "threadpoolctl")
SPECS = dict(zip(
    (line.split(">=")[0].split("==")[0] for line in (ROOT / "requirements.txt").read_text().splitlines()),
    (ROOT / "requirements.txt").read_text().splitlines(),
    strict=True,
))
MODULES = ["src.artifacts", "src.data.sources", "src.data.preprocess"]
EVAL = ["src.evaluation.protocol", "src.evaluation.plots", "src.models.content"]
INTRO = {
    "09_cold_start_optimization": """# 09 · Cold-start ranking and shortlisting
Attach the eight matching private Kaggle notebook outputs. Use CPU. Each must contain a named stage folder with
`manifest.json` and all original artifacts, or its matching ZIP. No raw inputs or repository checkout are needed.

1. `01_preprocessing`, `02_content`, `03_mf`, `04_hybrid`
2. `05_optimization`, `06_optimization`, `07_ranking_optimization`, `08_final_models`

Discovery starts at `/kaggle/input`. To resolve duplicates set e.g.
`CONFIG["input_overrides"]["08_final_models"] = "/kaggle/input/my-run/08_final_models.zip"` in the configuration cell.
For a short wiring check set `smoke=True` in the dictionary and use a separate working directory.

## Experimental design
Reproduce the frozen 08 validation rankings before fitting. Measure retrieval, shortlist and top-ten losses separately.
Compare protected quotas, normalized and rank fusion, evidence-aware scoring, selective blending and a small
LightGBM challenger fitted on rank_train alone. Missing collaborative scores stay missing. User history and
item interaction support are separate. All no-history requests keep the 08 popularity shortcut.

Validation uses the original 420 queries per mode. Selection requires paired evidence of gains in both cold
shortlist and top-ten recall with quality and latency safeguards. Freeze decisions before the historical test.
The test is reused, so independent confirmation remains open. No policy is deployed here.""",
    "08_final_models": """# 08 · Final model validation and assembly

Attach the exact seven saved Notebook Outputs used for the verified 07 run. Select CPU and leave `smoke=False` for full validation. ZIP-only inputs need temporary extraction space. Use a fresh workspace when changing versions or modes.

## What gets evaluated

Preserve Notebook 07's linear shortlist and LambdaRank movie weights. Compare unmodified retrieval, content fallback for anchors without factors, and 5%, 10% and 20% semantic reserves. Filter the existing FAISS results by base-training counts. Cold items compete normally for the shortlist. Compare Notebook 04 personalized inference with popularity routing and semantic defaults for histories up to one or two interactions.

## Reading the results

Freeze both choices on validation before loading held-out queries. Separate cold-target retrieval, shortlist and top-ten hits from coverage and functional examples. Compare controls against Notebook 07's raw records. Timings exclude model initialization, database and network access. No training or deployment occurs here.

Download `/kaggle/working/08_final_models.zip` and keep the original input versions for local assembly. The ZIP contains the verified assembly plan and results. Large input files remain in the original outputs.""",
    "07_ranking_optimization": """# 07 · Advanced ranking optimization

Attach all six completed Notebook Outputs, using the exact versions that generated 06.
Each input needs its stage folder and manifest. Choose CPU and run the cells in order.
The default full experiment targets 30–90 minutes. Large legacy replays can take longer.
For a wiring check set `smoke=True`. Use a fresh working directory when switching modes.
The downloadable result is `/kaggle/working/07_ranking_optimization.zip`.""",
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
    "05_optimization": """# 05 · Recommendation optimization

Attach the completed **Notebook Outputs** of 01 Preprocessing, 02 Content, 03 Matrix Factorization,
and 04 Hybrid Ranker from the same preprocessing run. Mount the stage directories with their
manifests. Notebook 05 uses the mounted artifacts and needs no raw dataset or encoder download.

Use CPU by default. Set `use_gpu=True` on a GPU session to accelerate dense MF retrieval.
FAISS retrieval, sparse sources, and LightGBM run on CPU. For a quick integration run, set
`smoke=True`. This can use either the matching full outputs or a matching set of smoke outputs.
The full experiment sweeps budgets of 50, 100, 200, 500, and 1,000. Validation selects the
configuration for each mode before any test labels are loaded.

The results are written to `/kaggle/working/05_optimization/` and `/kaggle/working/05_optimization.zip`.""",
    "06_optimization": """# 06 · Retrieval and ranking optimization

Attach the saved outputs of **01 Preprocessing, 02 Content, 03 Matrix Factorization, 04 Hybrid and 05 Optimization**.
Use the exact 01–04 versions recorded by 05. Each mounted output must expose its stage directory and manifest.
The attached artifacts supply the datasets, embeddings and models used here.

CPU is the recommended accelerator. NumPy, CPU FAISS and LightGBM handle the full workflow.
When a compatible FAISS CUDA build is already available, the notebook can use it for collaborative flat indexes.
`smoke=False` runs the full experiment. Use `smoke=True` for smaller integration cohorts.
Successful runs write `/kaggle/working/06_optimization/` and `/kaggle/working/06_optimization.zip`.

## Experiment order

1. Verify input files and fingerprints. Create static candidate indexes and record cold initialization.
2. Compare exact and approximate semantic search using validation queries and identical reference corpora.
3. Screen retrieval budgets and fusion strategies. Shortlist configurations using measured latency and recall.
4. Fit and compare rankers on frozen prior windows. Save validation selections before opening test labels.
5. Evaluate paired and native pipelines, cold-start coverage, cache behavior and operational costs.
6. Verify each output's size and SHA-256 in the archive before publishing the completion manifest.""",
}
FLOW = {
    "09_cold_start_optimization": """
        from src.evaluation.run09 import run09
        from src.artifacts import read_json
        state = run09(WORK, CONFIG, MODULE_SOURCE)
        output = WORK / STAGE
        print("Smoke run" if state["smoke"] else "Full run", state["elapsed_seconds"], "seconds")
        display(pd.DataFrame(state["selection"]).T)
        display(pd.DataFrame(read_json(output / "data_audit.json")["prior_routes"]))
        display(pd.DataFrame(read_json(output / "baseline_metrics.json")["replay"]["test"]).T)
    """,
    "08_final_models": """
        from src.evaluation.final08 import run08

        results = run08(WORK, CONFIG, MODULE_SOURCE)
        display(pd.DataFrame({mode: dict(ndcg10=row["ndcg10"], candidate_recall=row["candidate_recall"],
                cold_pairs=row["cold_retrieved"], cold_hits=row["cold_hits"], **row["latency"])
                for mode, row in results.items()}).T)
    """,
    "07_ranking_optimization": """
        from src.evaluation.run07 import run07

        summary = run07(WORK, CONFIG, IMPLEMENTATION, AUDIT_TEXT)
        display(pd.DataFrame({mode: {
            "validation selection": result["selection"],
            "held-out NDCG@10": result["heldout"]["ndcg10"],
            "candidate recall": result["heldout"]["candidate_recall"],
            "P95 ms": result["heldout"]["p95"]
        } for mode, result in summary.items()}).T)
    """,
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
    "05_optimization": """
        from src.evaluation.optimization_run import run_optimization

        summary = run_optimization(WORK, CONFIG, AUDIT_TEXT)
        display(pd.DataFrame({
            mode: {"retrieval": result["selected"]["method"], "budget": result["selected"]["k"],
                   "test_candidate_recall": result["candidate_recall"],
                   "frozen_ndcg10": result["frozen"]["ndcg10"], "test_ndcg10": result["test"]["ndcg10"]}
            for mode, result in summary.items()
        }).T)
    """,
    "06_optimization": """
        from src.evaluation.run06 import run06

        summary = run06(WORK, CONFIG, NOTEBOOK_CODE_SHA256, AUDIT_TEXT)
        display(pd.DataFrame({
            mode: {"validation selection": result["selected"],
                   "held-out NDCG@10": result["heldout"][result["selected"]]["ndcg10"],
                   "held-out candidate recall": result["heldout"][result["selected"]]["candidate_recall"]}
            for mode, result in summary.items()
        }).T)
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


def dependency_cell(specs, allow_installed_faiss=False):
    source = f"DEPENDENCIES = {specs!r}\n" + textwrap.dedent("""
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
    """)
    if allow_installed_faiss:
        check = "    if version is None or not requirement.specifier.contains(version, prereleases=True):"
        source = source.replace(check, textwrap.indent(textwrap.dedent("""\
            if requirement.name == "faiss-cpu":
                try:
                    import faiss
                    version = faiss.__version__
                except (ImportError, OSError):
                    version = None
            """), "    ") + check)
    return code(source)


def build(only=None):
    entries = [
        ("01_preprocessing", "01_data_preprocessing", MODULES, (*BASE_DEPS, "kagglehub")),
        ("02_content", "02_sentence_bert", [*MODULES, *EVAL, "src.evaluation.content_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub", "sentence-transformers", "transformers")),
        ("03_mf", "03_matrix_factorization", [*MODULES, *EVAL, "src.models.factorization", "src.evaluation.mf_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub")),
        ("04_hybrid", "04_hybrid_lightgbm_ranker",
         [*MODULES, *EVAL, "src.models.factorization", "src.ranking.hybrid", "src.evaluation.hybrid_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "kagglehub", "lightgbm")),
        ("05_optimization", "05_recommendation_optimization",
         [*MODULES, *EVAL, "src.models.factorization", "src.ranking.hybrid",
          "src.ranking.optimized_retrieval", "src.ranking.optimized_ranker",
          "src.evaluation.optimization_metrics", "src.evaluation.optimization_run"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "lightgbm")),
        ("06_optimization", "06_retrieval_ranking_optimization",
         [*MODULES, *EVAL, "src.models.factorization", "src.ranking.hybrid",
          "src.ranking.optimized_retrieval", "src.ranking.optimized_ranker",
          "src.evaluation.optimization_metrics", "src.evaluation.optimization_run",
          "src.ranking.retrieval06", "src.ranking.ranker06", "src.evaluation.ann06",
          "src.evaluation.benchmark06", "src.evaluation.visuals06", "src.evaluation.run06"],
         (*BASE_DEPS, *RETRIEVAL_DEPS, "lightgbm")),
    ]
    entries.append(("07_ranking_optimization", "07_ranking_optimization",
                    [*entries[-1][2], "src.ranking.features07", "src.ranking.training07",
                     "src.evaluation.benchmark07", "src.evaluation.report07", "src.evaluation.run07"],
                    entries[-1][3]))
    entries.append(("08_final_models", "08_final_model_validation",
                    [*entries[-1][2], "src.inference.artifacts", "src.inference.schemas",
                     "src.inference.engine", "src.inference.ingestion", "src.evaluation.final08"],
                    entries[-1][3]))
    entries.append(("09_cold_start_optimization", "09_cold_start_optimization",
                    [*entries[-1][2], "src.inference.cold09", "src.evaluation.metrics09",
                     "src.evaluation.audit09", "src.evaluation.report09", "src.evaluation.run09"],
                    entries[-1][3]))
    directory = ROOT / "notebooks"
    directory.mkdir(exist_ok=True)
    for stage, name, modules, dependencies in entries:
        if only and stage != only:
            continue
        defaults = dict(CONFIG["common"], **CONFIG[stage])
        smoke = (CONFIG["smoke_overrides"][stage] if stage in {"05_optimization", "06_optimization", "07_ranking_optimization", "08_final_models", "09_cold_start_optimization"} else
                 dict(CONFIG["smoke_overrides"]["common"], **CONFIG["smoke_overrides"].get(stage, {})))
        cells = [
            nb.v4.new_markdown_cell(INTRO[stage]),
            code(f"STAGE = {stage!r}\n# Set smoke=True here for a limited integration run.\n"
                 f"CONFIG = {pformat(defaults, sort_dicts=False)}\n"
                 f"SMOKE_OVERRIDES = {pformat(smoke, sort_dicts=False)}"),
            dependency_cell([SPECS[package] for package in dependencies], allow_installed_faiss=stage in {"06_optimization", "07_ranking_optimization", "08_final_models", "09_cold_start_optimization"}),
            nb.v4.new_markdown_cell("## Embedded implementation\nThese cells provide the pipeline source for a standalone Kaggle run."),
            code(BOOTSTRAP), *(module_cell(module) for module in modules), code(SETUP),
            nb.v4.new_markdown_cell("## Execute and inspect outputs"),
            code(FLOW[stage]),
        ]
        if stage == "05_optimization":
            audit = (ROOT / "docs/optimization_audit.md").read_text(encoding="utf-8")
            cells[1:1] = [nb.v4.new_markdown_cell(audit), code(f"AUDIT_TEXT = {audit!r}")]
        if stage == "06_optimization":
            audit = (ROOT / "docs/retrieval_ranking_audit.md").read_text(encoding="utf-8")
            digest = hashlib.sha256()
            for module in modules:
                digest.update(module_cell(module).source.encode("utf-8"))
            digest.update(FLOW[stage].encode("utf-8"))
            cells[1:1] = [nb.v4.new_markdown_cell(audit), code(
                f"AUDIT_TEXT = {audit!r}\nNOTEBOOK_CODE_SHA256 = {digest.hexdigest()!r}")]
        if stage == "09_cold_start_optimization":
            cells.extend([
                nb.v4.new_markdown_cell("## Validation ablations and trade-offs\nCold recall uses relevant item pairs. A blank rate means the denominator is zero."),
                code("""
                    from IPython.display import Image
                    comparisons = pd.read_csv(output / "ablation_results.csv")
                    for mode, rows in comparisons.groupby("mode"):
                        display(rows.round(6))
                        display(Image(filename=str(output / f"{mode}_validation.png")))
                """),
                nb.v4.new_markdown_cell("## Frozen test, subgroups and examples\nNo test-driven switching. An empty subgroup has no historical relevance estimate. Functional probes are separate."),
                code("""
                    print((output / "final_summary.md").read_text(encoding="utf8"))
                    for mode, result in read_json(output / "heldout_evaluation.json").items():
                        chosen = result["metrics"][result["frozen"]]
                        display(pd.DataFrame(chosen["paired"]).T)
                        display(pd.DataFrame(chosen["groups"]).T.reindex(columns=["queries","ndcg10","candidate_recall","cold_top10_recall","diversity"]))
                    examples = pd.read_parquet(output / "examples.parquet")
                    display(examples[examples.split == "test"])
                    print("Download", WORK / state["archive"])
                """)])
        if stage in {"08_final_models", "09_cold_start_optimization"}:
            cells[4].source = "MODULE_SOURCE = {}\n" + cells[4].source + "\n    MODULE_SOURCE[name] = source"
        if stage == "07_ranking_optimization":
            audit = (ROOT / "docs/ranking_audit07.md").read_text(encoding="utf-8")
            cells[3:3] = [nb.v4.new_markdown_cell(audit)]
            bootstrap = next(cell for cell in cells if cell.source.startswith("import sys\nimport types"))
            bootstrap.source = ("MODULE_SOURCE = {}\n" + bootstrap.source +
                                "\n    MODULE_SOURCE[name] = source")
            cells.insert(-1, code(f"AUDIT_TEXT = {audit!r}\n" +
                "IMPLEMENTATION = '\\n'.join('# ' + name + '\\n' + source for name, source in MODULE_SOURCE.items())"))
        for index, cell in enumerate(cells):
            cell.id = f"{stage.replace('_', '-')}-{index:02d}"
        workbook = nb.v4.new_notebook(cells=cells, metadata={
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "file_extension": ".py", "mimetype": "text/x-python"},
        })
        nb.validate(workbook)
        nb.write(workbook, directory / f"{name}.ipynb")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=INTRO, help="Build only this notebook stage.")
    build(parser.parse_args().only)
