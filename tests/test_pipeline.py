"""Local CPU smoke tests using a deliberately small multilingual fixture."""
import ast
import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import types
import zipfile
from pathlib import Path

import nbformat
import numpy as np
import pandas as pd
import pytest
import torch

from src.artifacts import SPLITS, find_stage, read_json, require_same_run
from src.data import sources
from src.evaluation.protocol import Query, available, eligible, historical_queries, metrics_at
from src.models.content import Content, build_index
from src.models.factorization import BiasedMF, Factors
from src.ranking.hybrid import Hybrid

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = json.loads((ROOT / "configs/defaults.json").read_text(encoding="utf-8"))


def test_notebooks_are_current_and_all_code_compiles():
    original = ROOT / "notebooks"
    for file in original.glob("*.ipynb"):
        notebook = nbformat.read(file, as_version=4)
        nbformat.validate(notebook)
        for cell in notebook.cells:
            if cell.cell_type == "code":
                tree = ast.parse(cell.source)
                compile(tree, file.name, "exec")
                statement = tree.body[0]
                if (isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call)
                        and getattr(statement.value.func, "id", None) == "install_module"):
                    name, source = (item.value for item in statement.value.args)
                    compile(source, name, "exec")
                    assert source.strip() == (ROOT / (name.replace(".", "/") + ".py")).read_text(
                        encoding="utf-8").strip()
    assert len(list(original.glob("*.ipynb"))) == 9


class FixtureEncoder:
    """Deterministic vectors test wiring and resume without defining model quality."""
    calls = 0

    def __init__(self, *args, **kwargs):
        pass

    def get_sentence_embedding_dimension(self):
        return 4

    def encode(self, texts, **kwargs):
        self.__class__.calls += len(texts)
        return np.asarray([[1, "Drama" in s, "Comedy" in s, "Action" in s] for s in texts], np.float32)


def dataset(root):
    root.mkdir()
    tmdb_records = []
    langs = ("te", "hi", "ta", "ml", "kn", "bn", "mr", "en", "ja")
    for i in range(25):
        lang = langs[i % len(langs)]
        tmdb_records.append(dict(id=100+i, title=f"Film {i}", original_title="తెలుగు సినిమా" if i == 0 else f"Film {i}",
                                 overview="" if i == 1 else f"Story about a travelling artist {i}",
                                 original_language=lang, release_date="1985-01-01",
                                 genres=("Drama", "Comedy", "Action")[i % 3],
                                 keywords='["journey", "music"]', cast="Actor A, Actor B",
                                 crew='[{"job":"Director","name":"Director A"}]',
                                 imdb_id=f"tt{1000+i}", production_countries="IN" if lang in langs[:7] else "JP"))
    tmdb_records.extend([dict(tmdb_records[0], overview=""), dict(tmdb_records[0], id="bad")])
    pd.DataFrame(tmdb_records).to_csv(root / "TMDB_all_movies.csv", index=False)
    movie_ids = list(range(1, 31))
    pd.DataFrame({"movieId": movie_ids, "title": [f"Movie {i} (1985)" for i in movie_ids],
                  "genres": [("Drama", "Comedy", "Action")[i % 3] for i in movie_ids]}).to_csv(
        root / "movies.csv", index=False)
    pd.DataFrame({"movieId": movie_ids,
                  "tmdbId": [100 + i - 1 if i <= 20 else "" for i in movie_ids],
                  "imdbId": [999999 if i == 20 else 1000 + i - 1 for i in movie_ids]}).to_csv(
        root / "links.csv", index=False)

    rng = np.random.default_rng(42)
    fields = []
    for user in range(1, 45):
        order = rng.permutation(np.arange(1, 29))
        for i, movie in enumerate(order):
            if user >= 43 and i < 20:
                continue
            rating = 4.5 if i % 4 else 3.0
            fields.append((user, movie, rating, 1_250_000_000 + i * 100 + user))
        fields.append((user, 29, 5.0, 1_250_010_000 + user))
    fields.extend([(1, 1, 1.0, 1_260_000_000), (1, 1, 12.0, 1_260_000_002),
                   (2, 999, 4.5, 1_250_000_105)])
    pd.DataFrame(fields, columns=["userId", "movieId", "rating", "timestamp"]).to_csv(
        root / "ratings.csv", index=False)
    pd.DataFrame([(1, 30, "fallback tag", 1_249_000_000), (1, 30, "future tag", 1_270_000_000)],
                 columns=["userId", "movieId", "tag", "timestamp"]).to_csv(root / "tags.csv", index=False)


def run_notebook(file, root, work, encoder_path):
    notebook = nbformat.read(ROOT / "notebooks" / file, as_version=4)
    original_modules = {name: module for name, module in sys.modules.items()
                        if name == "src" or name.startswith("src.")}
    namespaces = {}
    try:
        for cell in notebook.cells:
            if cell.cell_type != "code":
                continue
            if cell.source.startswith("DEPENDENCIES"):
                # A separate environment import check covers compiled packages. Test no install
                # by treating already provisioned dependency versions as compatible.
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                exec(compile(cell.source, file, "exec"), namespaces)
            if cell.source.startswith("STAGE"):
                namespaces["CONFIG"].update(smoke=True, input_root=str(root), work_root=str(work),
                                            zip_limit_mib=5, threads=1)
                namespaces["SMOKE_OVERRIDES"].update(query_limit=80)
                if namespaces["STAGE"] == "02_content" and encoder_path:
                    namespaces["CONFIG"]["encoder_path"] = encoder_path
                if namespaces["STAGE"] == "03_mf":
                    namespaces["SMOKE_OVERRIDES"].update(mf_batch_size=256)
    finally:
        # Embedded modules are isolated from the importable modules used by unit tests.
        for name in list(sys.modules):
            if name == "src" or name.startswith("src."):
                del sys.modules[name]
        sys.modules.update(original_modules)
        for name, module in original_modules.items():
            parent, _, attr = name.rpartition(".")
            if parent in original_modules:
                setattr(original_modules[parent], attr, module)


@pytest.fixture(scope="module")
def smoke(tmp_path_factory):
    root = tmp_path_factory.mktemp("cinematch")
    inputs, work = root / "inputs", root / "working"
    dataset(inputs)
    encoder_path = os.environ.get("CINEMATCH_TEST_ENCODER")
    with pytest.MonkeyPatch.context() as monkeypatch:
        if not encoder_path:
            module = types.ModuleType("sentence_transformers")
            module.SentenceTransformer = FixtureEncoder
            monkeypatch.setitem(sys.modules, "sentence_transformers", module)
        for file in sorted((ROOT / "notebooks").glob("*.ipynb")):
            run_notebook(file.name, inputs, work, encoder_path)
            if file.name.startswith("02") and not encoder_path:
                first = FixtureEncoder.calls
                assert first > 0
                run_notebook(file.name, inputs, work, encoder_path)
                assert FixtureEncoder.calls == first
    return work


def test_union_temporal_integrity_and_tags(smoke):
    prep = smoke / "01_preprocessing"
    catalogue = pd.read_parquet(prep / "catalogue.parquet")
    report = read_json(prep / "preprocessing_report.json")
    assert report["union_movies"] == 36
    assert report["overlap"] == 19
    assert report["tmdb_only"] == 6
    assert report["movielens_only"] == 11
    assert report["imdb_conflicts_unlinked"] == 1
    assert report["tmdb_rows_read"] == 27
    assert all(report["languages"][lang] for lang in ("te", "hi", "ta", "ml", "kn", "bn", "mr"))
    assert catalogue.original_title.eq("తెలుగు సినిమా").any()
    chunks = [pd.read_parquet(prep / f"{name}.parquet") for name in SPLITS]
    for earlier, later in zip(chunks[:-1], chunks[1:], strict=True):
        assert earlier.timestamp.max() < later.timestamp.min()
    all_ratings = pd.concat(chunks)
    assert not all_ratings.duplicated(["user_id", "movie_id"]).any()
    assert all_ratings.rating.between(0.5, 5).all()
    movie = catalogue[catalogue.key == "ml:30"].iloc[0]
    assert list(movie.tags) == ["fallback tag"]
    assert not movie.has_ratings
    queries = historical_queries(prep, SPLITS[:2], "rank_train", "personal", catalogue, DEFAULTS["common"])
    assert all(not (set(query.seen) & query.relevant) for query in queries)
    with pytest.raises(ValueError, match="not strictly earlier"):
        historical_queries(prep, ("test",), "rank_train", "personal", catalogue, DEFAULTS["common"])


def test_artifact_roundtrip_and_cross_dataset_scores(smoke):
    manifests = [find_stage(stage, files, [smoke])[1] for stage, files in (
        ("01_preprocessing", ("catalogue.parquet",)), ("02_content", ("semantic.faiss",)),
        ("03_mf", ("mf_factors.npz",)), ("04_hybrid", ("movie_lightgbm.txt", "personal_lightgbm.txt")),
    )]
    require_same_run(*manifests)
    assert all((smoke / f"{item['stage']}.zip").is_file() for item in manifests)
    with pytest.raises(ValueError, match="same preprocessing"):
        require_same_run(manifests[0], {"identity": {"smoke": False}})
    catalogue = pd.read_parquet(smoke / "01_preprocessing" / "catalogue.parquet")
    release = available(catalogue)
    content = Content.load(smoke / "02_content", catalogue, release, 1)
    assert np.allclose(np.linalg.norm(content.embeddings, axis=1), 1.0)
    factors = Factors(smoke / "03_mf", release)
    future = int(catalogue.loc[catalogue.key.eq("ml:29"), "movie_id"].iloc[0])
    assert factors.counts[future] == 0 and factors.movie_rows[future] == -1
    checkpoint = torch.load(smoke / "03_mf" / "mf_best.pt", weights_only=True)
    model = BiasedMF(checkpoint["users"], checkpoint["items"], checkpoint["dimensions"], 0.0)
    model.load_state_dict(checkpoint["model"])
    assert np.allclose(model.items.weight.detach().numpy(), factors.items)

    engine = Hybrid(catalogue, content, factors, dict(DEFAULTS["common"], **DEFAULTS["04_hybrid"]))
    tmdb = int(catalogue.loc[catalogue.in_tmdb & ~catalogue.in_movielens, "movie_id"].iloc[0])
    ml = int(catalogue.loc[~catalogue.in_tmdb & catalogue.in_movielens, "movie_id"].iloc[0])
    for anchor, target in ((tmdb, ml), (ml, tmdb)):
        query = Query(anchor, (anchor,))
        assert target in content.semantic_candidates(query, len(catalogue))
        features = engine.features(query, np.array([target]))
        assert features.semantic_available.iat[0] == 1
        assert np.isnan(features.cf_similarity.iat[0])
    assert np.array_equal(engine.rank(Query(-1, user=-1), 10), factors.popular[:10])
    examples = read_json(smoke / "04_hybrid" / "cross_dataset_examples.json")
    assert examples["tmdb_only"]["cross_source_semantic_candidates"]
    assert examples["movielens_only"]["cross_source_semantic_candidates"]
    assert examples["overlap_with_cf"]["recommendations"]
    assert examples["without_ratings"]["recommendations"]


def test_optimization_artifact_roundtrip_and_reproducibility(smoke, tmp_path):
    stage, manifest = find_stage("05_optimization", ("heldout_per_query.parquet", "heldout_benchmarks.json",
                                                     "movie_optimized_lightgbm.txt", "personal_optimized_lightgbm.txt"),
                                 [smoke])
    inputs = smoke.parent / "inputs"
    assert manifest["status"] == "complete" and manifest["config"]["smoke"]
    baseline = read_json(smoke / "04_hybrid" / "hybrid_metrics.json")
    assert read_json(stage / "notebook04_frozen_metrics.json") == baseline
    report = read_json(stage / "heldout_benchmarks.json")
    for mode in ("movie", "personal"):
        frozen = report["frozen"][mode]["ndcg10"]
        replay = report["test"][mode]["native"]["notebook4_lightgbm"]["quality"]["ndcg10"]
        assert replay == pytest.approx(frozen)
        assert report["paired_bootstrap"][mode]["common_pool"]["candidate_recall"]["delta"] == 0
    raw = pd.read_parquet(stage / "heldout_per_query.parquet")
    assert all(len(ranked) == len(set(ranked)) for ranked in raw.recommended_ids)
    cold = read_json(stage / "cold_start.json")["functional"]
    assert cold["new_user_no_history"]["queries"] == 1
    assert cold["new_user_seeded"]["queries"] > 0
    assert (smoke / "05_optimization.zip").is_file()

    first = raw[["mode", "scope", "model", "query", "ndcg10", "recommended_ids"]]
    repeat_work = tmp_path / "repeat"
    for upstream in ("01_preprocessing", "02_content", "03_mf", "04_hybrid"):
        shutil.copytree(smoke / upstream, repeat_work / upstream)
    run_notebook("05_recommendation_optimization.ipynb", inputs, repeat_work, None)
    repeat = pd.read_parquet(repeat_work / "05_optimization" / "heldout_per_query.parquet")
    pd.testing.assert_frame_equal(first, repeat[first.columns])


def test_notebook06_preserves_benchmarks_and_verifies_publication(smoke):
    output, manifest = find_stage("06_optimization", ("end_to_end_results.json", "query_level_metrics.parquet",
                                                      "canonical_movie_ids.parquet", "latency.json"), [smoke])
    expected = read_json(smoke / "05_optimization" / "heldout_benchmarks.json")
    assert read_json(output / "frozen_references.json") == expected
    assert manifest["status"] == "complete" and manifest["config"]["smoke"]
    result = read_json(output / "end_to_end_results.json")
    selected = read_json(output / "model_selection.json")
    for mode in ("movie", "personal"):
        assert {"04+04", "04+05", "05+05", "06+04", "06+05"}.issubset(result[mode]["metrics"])
        assert selected[mode]["selected"] in selected[mode]["validation"]
        assert result[mode]["metrics"]["04+04"]["ndcg10"] == pytest.approx(expected["frozen"][mode]["ndcg10"])
        assert result[mode]["metrics"]["05+05"]["ndcg10"] == pytest.approx(
            expected["test"][mode]["native"]["optimized_lightgbm"]["quality"]["ndcg10"])
    with zipfile.ZipFile(smoke / "06_optimization.zip") as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("manifest.json")) == manifest
        for file in manifest["artifacts"]:
            payload = archive.read(file["filename"])
            assert len(payload) == file["bytes"]
            assert hashlib.sha256(payload).hexdigest() == file["sha256"]
    original_hash = hashlib.sha256((smoke / "06_optimization.zip").read_bytes()).hexdigest()
    run_notebook("06_retrieval_ranking_optimization.ipynb", smoke.parent / "inputs", smoke, None)
    assert hashlib.sha256((smoke / "06_optimization.zip").read_bytes()).hexdigest() == original_hash


def test_notebook07_archive_equivalence_and_replay(smoke):
    stage = "07_ranking_optimization"
    folder, manifest = find_stage(stage, ("frozen_selection.json", "engineering_report.md", "segments.json"), [smoke])
    archive = smoke / f"{stage}.zip"
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert json.loads(bundle.read("manifest.json")) == manifest
        for item in manifest["artifacts"]:
            data = bundle.read(item["filename"])
            assert len(data) == item["bytes"] and hashlib.sha256(data).hexdigest() == item["sha256"]
    six = read_json(smoke / "06_optimization" / "end_to_end_results.json")
    for mode in ("movie", "personal"):
        checks = read_json(folder / f"{mode}_legacy_equivalence.json")
        assert checks["passed"] and all(r["passed"] for r in checks["checks"])
        metrics = read_json(folder / f"test_{mode}_evaluation.json")["metrics"]
        for pool in ("04", "06"):
            assert metrics[pool + "/original05"]["ndcg10"] == pytest.approx(metrics[pool + "/fast05"]["ndcg10"])
            assert metrics[pool + "/" + pool]["ndcg10"] == pytest.approx(six[mode]["metrics"][pool + "+" + pool]["ndcg10"])
        assert metrics["06/single"]["candidate_recall"] == metrics["06/06"]["candidate_recall"]
        assert read_json(folder / f"{mode}_diagnostics.json")["validation"]["injected_training_only"] == 0
        assert f"{mode}_test_queries.parquet" in read_json(folder / f"checkpoint_test_{mode}.json")["files"]
        trials = read_json(folder / f"{mode}_trials.json")["trials"]
        assert "training_pool04" in {row["name"] for row in trials}
        assert any(k.startswith("06/stage2_") for k in metrics)
    previous = hashlib.sha256(archive.read_bytes()).hexdigest()
    run_notebook("07_ranking_optimization.ipynb", smoke.parent / "inputs", smoke, None)
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == previous


def test_notebook07_request_boundaries(smoke):
    from src.evaluation.benchmark07 import request
    from src.evaluation.run07 import build_contexts, checked_inputs

    config = read_json(smoke / "07_ranking_optimization" / "manifest.json")["config"]
    stages, _ = checked_inputs(config, smoke)
    contexts, _ = build_contexts(stages, config, [])
    ctx = contexts["personal"]
    movies = np.arange(len(ctx.engine.ids), dtype=np.int32)
    with pytest.raises(ValueError, match="canonical catalogue"):
        request(ctx, "06/06", Query(-1, (len(movies),), user=-1), None, None)
    assert not len(request(ctx, "06/06", Query(-1, user=-1, seen=movies), None, None)[0])
    sparse = Query(-1, (0,), user=-1, seen=movies[:1], history_size=1)
    top = request(ctx, "06/06", sparse, None, None)[0]
    assert len(top) and 0 not in top
    new = Query(-1, user=-1)
    top = request(ctx, "06/06", new, None, None)[0]
    assert len(top) and np.array_equal(top, ctx.engine.factors.popularity(new, len(top)))


def test_notebook07_grouping_and_cold_simulation():
    from src.ranking.features07 import INDEX, NAMES, Group
    from src.ranking.training07 import SAMPLERS, grouped

    assert len(set(NAMES)) == len(NAMES)
    x = np.ones((100, len(NAMES)), np.float32)
    x[:, INDEX["cf_similarity"]] = np.nan
    labels = np.zeros(100, np.int8)
    labels[[3, 23]] = 1
    group = Group(Query(100, (100,)), np.arange(100), x, labels, np.arange(100), 100)
    empty = group.take(np.array([], dtype=int))
    for strategy in SAMPLERS:
        frame, y, sizes, _ = grouped([empty, group, group], strategy, 8, 42)
        assert sizes == [10, 10] and y.sum() == 4
        assert np.isnan(frame[:, INDEX["cf_similarity"]]).all()
    masked, _, _, count = grouped([group], "natural", 0, 42, mask=True)
    assert 0 < count < 100
    assert np.count_nonzero(masked[:, INDEX["has_factor"]] == 0) == count
    assert x[:, INDEX["has_factor"]].all()


def test_notebook06_deduplicates_ignores_empty_sources_and_validates_ids():
    from src.evaluation.protocol import Query
    from src.ranking.optimized_retrieval import SourceLists
    from src.ranking.retrieval06 import METHODS, RequestCache, fuse06, validate_query

    lists = SourceLists({"popularity": (np.array([1, 2, 5]), np.array([1.0, 0.5, 0.])),
                         "semantic": (np.array([2, 9]), np.array([0.9, 0.7])),
                         "metadata": (np.array([], dtype=np.int32), np.array([]))})
    query = Query(0, (0,))
    for method in METHODS:
        result = fuse06(lists, {"k": 3, "method": method, "rrf_constant": 60}, query)
        assert len(result) == len(set(result)) == 3
        assert set(result) <= {1, 2, 5, 9}
    assert not len(fuse06(SourceLists({}), {"k": 3, "method": "rrf"}, query))
    with pytest.raises(ValueError, match="canonical catalogue"):
        validate_query(Query(-1, (-1,)), 4)
    cache = RequestCache(2)
    assert cache.get(query, None, lambda: 12) == (12, False)
    assert cache.get(query, None, lambda: 34) == (12, True)


def test_notebook06_labels_retrained_legacy_models(smoke, tmp_path):
    from src.evaluation.run06 import load_models
    from src.ranking.hybrid import FEATURES
    from src.ranking.optimized_retrieval import Retrieval
    from src.ranking.retrieval06 import FastRetriever

    prep, old4, old5 = (smoke / name for name in ("01_preprocessing", "04_hybrid", "05_optimization"))
    catalogue = pd.read_parquet(prep / "catalogue.parquet")
    release = available(catalogue)
    content = Content.load(smoke / "02_content", catalogue, release, 1)
    factors = Factors(smoke / "03_mf", release)
    frozen = read_json(old4 / "manifest.json")["config"]
    config05 = read_json(old5 / "manifest.json")["config"]
    config06 = {**DEFAULTS["common"], **DEFAULTS["06_optimization"],
                **DEFAULTS["smoke_overrides"]["06_optimization"], "smoke": True, "threads": 1}
    end = read_json(prep / "preprocessing_report.json")["windows"]["base_train"]["last"]
    engine = FastRetriever(Retrieval(Hybrid(catalogue, content, factors, frozen), prep, end, config05), config06)
    modified = tmp_path / "04"
    modified.mkdir()
    contents = (old4 / "movie_lightgbm.txt").read_bytes()
    assert b"feature_names=semantic " in contents
    (modified / "movie_lightgbm.txt").write_bytes(contents.replace(b"feature_names=semantic ", b"feature_names=bad_name ", 1))
    skipped = []
    models, paths, flags = load_models(engine, {"04": modified, "05": old5},
        {"specs": read_json(old5 / "selected_configurations.json"), "schemas": read_json(old5 / "ranker_schemas.json")},
        "movie", prep, frozen, config05, config06, tmp_path, skipped)
    assert flags == {"04": False, "05": True}
    assert paths["04"].name == "movie_notebook04_retrained_lightgbm.txt"
    assert models[0].feature_name() == list(FEATURES)
    assert skipped[0]["status"] == "substituted"


def test_ivf_index_preserves_movie_ids(tmp_path):
    vectors = np.random.default_rng(3).normal(size=(160, 8)).astype(np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    config = dict(DEFAULTS["common"], **DEFAULTS["02_content"])
    config.update(ivf_min_rows=10, ivf_train_rows=160, ivf_lists=3, ivf_probes=3, threads=1)
    index = build_index(vectors, tmp_path, config)
    scores, neighbors = index.search(vectors[[0, 35, 123]], 1)
    assert index.nlist == 3
    assert neighbors.ravel().tolist() == [0, 35, 123]
    assert np.allclose(scores, 1.0)


def test_masks_anchors_and_future_movies_even_with_sparse_user_history():
    query = Query(22, (1,), user=22, seen=np.array([2]), cutoff=20)
    available_at = np.array([-1, 9, 10, 21, 20])
    assert np.flatnonzero(eligible(np.arange(5), query, available_at)).tolist() == [0, 4]


def test_official_archive_checksum_and_file_selection(tmp_path, monkeypatch):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as bundle:
        for name in (*sources.ML_FILES, "tags.csv", "README.txt"):
            bundle.writestr(f"ml-32m/{name}", name)
    raw = archive.getvalue()
    checksum = hashlib.md5(raw).hexdigest()
    responses = {sources.ML_URL + ".md5": f"{checksum}  ml-32m.zip".encode(), sources.ML_URL: raw}
    monkeypatch.setattr(sources.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(responses[url]))
    root, observed = sources.download_official(tmp_path)
    assert observed == checksum and (root / "links.csv").read_text() == "links.csv"
    (tmp_path / "ml-32m.zip").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="failed the GroupLens checksum"):
        sources.download_official(tmp_path)


@pytest.mark.parametrize("prefix", [(), ("owner",), ("datasets", "owner")])
def test_discover_uses_kaggle_mounts(tmp_path, monkeypatch, prefix):
    inputs = tmp_path / "input"
    fixture = tmp_path / "fixture"
    dataset(fixture)
    attached = []
    for handle, files in (
        (sources.TMDB, ["TMDB_all_movies.csv"]),
        (sources.ML_KAGGLE, [*sources.ML_FILES, "tags.csv"]),
    ):
        owner, slug = handle.split("/")
        mount = inputs.joinpath(*(owner if part == "owner" else part for part in prefix), slug)
        mount.mkdir(parents=True)
        for filename in files:
            (fixture / filename).rename(mount / filename)
        attached.append(mount)
    hub = types.ModuleType("kagglehub")
    monkeypatch.setitem(sys.modules, "kagglehub", hub)
    config = dict(DEFAULTS["common"], **DEFAULTS["01_preprocessing"])
    config.update(input_root=str(inputs), smoke=True)

    tmdb, ml, _ = sources.discover(config, tmp_path)

    assert tmdb == attached[0] / "TMDB_all_movies.csv"
    assert ml == attached[1]


def test_discover_explains_kaggle_save_attachment_error(tmp_path, monkeypatch):
    class BackendError(Exception):
        pass

    def reject_attachment(handle):
        assert handle == DEFAULTS["01_preprocessing"]["tmdb_kaggle_handle"]
        raise BackendError("New Datasets cannot be attached in non-interactive sessions.")

    hub = types.ModuleType("kagglehub")
    hub.dataset_download = reject_attachment
    exceptions = types.ModuleType("kagglehub.exceptions")
    exceptions.BackendError = BackendError
    monkeypatch.setitem(sys.modules, "kagglehub", hub)
    monkeypatch.setitem(sys.modules, "kagglehub.exceptions", exceptions)
    config = dict(DEFAULTS["common"], **DEFAULTS["01_preprocessing"])
    config.update(input_root=str(tmp_path / "input"), smoke=True)

    with pytest.raises(FileNotFoundError, match=r"Add Input.*alanvourch/tmdb-movies-daily-updates"):
        sources.discover(config, tmp_path)


def test_metrics_penalize_missing_candidates_and_manifest_detects_tampering(smoke, tmp_path):
    assert np.allclose(metrics_at([5], {5, 9}, 2), [0.5, 0.5, 1 / (1 + 1 / np.log2(3)), 1, 1])
    stage = "02_content"
    output = tmp_path / stage
    output.mkdir()
    (output / "manifest.json").write_bytes((smoke / stage / "manifest.json").read_bytes())
    data = (smoke / stage / "semantic.faiss").read_bytes()
    (output / "semantic.faiss").write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    with pytest.raises(ValueError, match="Checksum mismatch"):
        find_stage(stage, ("semantic.faiss",), [output])


@pytest.fixture(scope="module")
def release(smoke, tmp_path_factory):
    from src.inference.artifacts import assemble
    from src.inference.engine import RecommendationEngine

    archive = smoke / "08_final_models.zip"
    dest = tmp_path_factory.mktemp("release") / "final"
    with pytest.raises(ValueError, match="Smoke"):
        assemble(smoke, archive, dest)
    assemble(smoke, archive, dest, allow_smoke=True)
    with pytest.raises(ValueError, match="complete"):
        RecommendationEngine.from_artifacts(dest)
    return RecommendationEngine.from_artifacts(dest, allow_smoke=True), dest


def test_final_archive_and_regression(smoke):
    from src.evaluation.run07 import verify_archive
    folder = smoke / "08_final_models"
    manifest = read_json(folder / "manifest.json")
    archive = smoke / "08_final_models.zip"
    verify_archive(archive, manifest)
    assert manifest["status"] == "complete" and manifest["smoke"]
    assert set(read_json(folder / "validation.json")["movie"]) == {
        "rollback", "conditional", "reserve_5", "reserve_10", "reserve_20"}
    for mode, check in read_json(folder / "regression.json").items():
        assert check["queries"] > 0
        assert check["queries"] == check["identical_top10"] and check["max_ndcg_error"] == 0
        raw = pd.read_parquet(folder / f"{mode}_test.parquet")
        rows = raw[raw.policy == manifest["selection"][mode]]
        assert rows.ndcg10.mean() == pytest.approx(manifest["metrics"][mode]["ndcg10"])
        assert (rows.cold_hits <= rows.cold_shortlist).all()
        assert (rows.cold_shortlist <= rows.cold_retrieved).all()
    before = hashlib.sha256(archive.read_bytes()).digest()
    run_notebook("08_final_model_validation.ipynb", smoke.parent / "inputs", smoke, None)
    assert hashlib.sha256(archive.read_bytes()).digest() == before


def test_engine_movie_and_cold(release):
    engine, _ = release
    assert engine.health()["ready"]
    warm = int(np.flatnonzero(~engine.cold)[0])
    cold = int(np.flatnonzero(engine.cold)[0])
    for anchor in [warm, cold, int(np.flatnonzero(~engine.base.has_overview)[0])]:
        results = engine.recommend_similar(anchor, 4)
        assert len(results) == 4 and len({r["movie_id"] for r in results}) == 4
        assert all(r["movie_id"] != anchor for r in results)
        assert results == engine.recommend_similar(anchor, 4)
        json.dumps(results, allow_nan=False)
    for quota in [5, 10, 20]:
        result = engine.movie(Query(warm, (warm,)), f"reserve_{quota}")
        assert result.semantic_count > 0 and engine.cold[result.pool].any()
        assert len(result.pool) == len(set(result.pool)) <= engine.config["retrieval"]["k"]
        assert np.isfinite(result.scores).all()
    assert engine.movie(Query(cold, (cold,)), "conditional").strategy == "content"
    consumed = np.arange(len(engine.cold), dtype=np.int32)
    assert not len(engine.movie(Query(warm, (warm,), seen=consumed), "reserve_10").ids)
    for anchor in [-1, len(engine.cold), "1", True]:
        with pytest.raises(ValueError):
            engine.recommend_similar(anchor)
    for n in [0, -1, 51, True, 1.5]:
        with pytest.raises(ValueError):
            engine.get_popular_movies(n)


def test_preferences_sparse_history_and_inputs(release):
    engine, _ = release
    pop = engine.get_popular_movies(3)
    assert [x["movie_id"] for x in pop] == [x["movie_id"] for x in engine.recommend_for_user([], 3)]
    assert engine.recommend_for_new_user(languages=["Telugu"]) == engine.recommend_for_new_user(languages=["te"])
    for item in engine.recommend_for_new_user(genres=["Drama"]):
        assert "drama" in engine.base.normalized(item["movie_id"])["genres"]
    assert engine.recommend_for_new_user(favorites=[0])
    assert engine.recommend_for_new_user(genres=["no-such-genre"]) == []
    history = [dict(movie_id=i, rating=4.5, timestamp=100 + i) for i in range(4)]
    for size in [1, 2, 4]:
        rows = engine.recommend_for_user(history[:size], 5)
        assert rows and all(r["movie_id"] >= size for r in rows)
    assert engine.personal(Query(9, (0,), user=-1, history_size=1), 2).strategy == "liked_content"
    for bad in [None, [None], [{}], [dict(history[0], rating=float("nan"))], [dict(history[0], movie_id=-2)],
                [dict(history[0], timestamp=2**62)], [dict(history[0], rating=True)]]:
        with pytest.raises(ValueError):
            engine.recommend_for_user(bad)
    with pytest.raises(ValueError):
        engine.recommend_for_new_user(languages="English")


def test_missing_corrupt_and_schema_mismatch(release, tmp_path):
    from src.inference.engine import RecommendationEngine
    _, folder = release
    root = tmp_path / "copy"
    shutil.copytree(folder, root)
    info = read_json(root / "manifest.json")
    schema = root / "feature_schema.json"
    schema.write_bytes(b"{}")
    with pytest.raises(ValueError, match="corrupt"):
        RecommendationEngine.from_artifacts(root, allow_smoke=True)
    row = next(x for x in info["artifacts"] if x["filename"] == schema.name)
    row.update(bytes=2, sha256=hashlib.sha256(b"{}").hexdigest())
    (root / "manifest.json").write_text(json.dumps(info))
    with pytest.raises(ValueError, match="schema"):
        RecommendationEngine.from_artifacts(root, allow_smoke=True)
    schema.rename(root / "missing.json")
    with pytest.raises(ValueError, match="missing"):
        RecommendationEngine.from_artifacts(root, allow_smoke=True)


def test_sidecar_ingestion(release, tmp_path):
    from src.inference.ingestion import SemanticSnapshot, build_sidecar
    engine, _ = release
    old = engine.base.catalogue.key.iloc[0]
    rows = [dict(key=old, title="Known"), dict(key="tmdb:99000001", title="New film", genres=["Drama"])]
    dest = tmp_path / "extra"
    ids = build_sidecar(engine, rows, dest, encoder=FixtureEncoder())
    assert ids[old] == 0 and ids[rows[1]["key"]] == len(engine.cold)
    search = SemanticSnapshot(engine, dest)
    assert len(engine.cold) in search.neighbors(0, 50)
    assert all(i < len(engine.cold) for i in search.neighbors(len(engine.cold)))
    with pytest.raises(ValueError):
        build_sidecar(engine, [dict(key="tmdb:1", title="")], tmp_path / "bad", encoder=FixtureEncoder())


def test_assembled_engine_replays_frozen_choices(smoke, release):
    from src.evaluation.final08 import queries
    engine, _ = release
    folder = smoke / "08_final_models"
    cfg = read_json(folder / "manifest.json")["config"]
    for mode in ("movie", "personal"):
        raw = pd.read_parquet(folder / f"{mode}_test.parquet")
        name = read_json(folder / "manifest.json")["selection"][mode]
        expected = raw[raw.policy == name].set_index("query_key")
        qs = queries(engine, smoke / "01_preprocessing", cfg, mode, "test")
        for q in qs:
            result = (engine.movie(q, engine.config["policy"]) if mode == "movie" else
                      engine.personal(q, engine.config["sparse_limit"], replay=engine.config["replay_personal"]))
            assert np.array_equal(result.ids, expected.loc[q.key, "recommended"])
    checks = read_json(folder / "functional.json")
    assert checks["rollback"]["valid"]
    assert all(any(row["cross_retrieved"] for row in checks["rollback"][key]) for key in ("tmdb_only", "ml_only"))


def test_notebook09_archive_replay_and_resume(smoke, tmp_path):
    from src.artifacts import sha256
    from src.evaluation.run07 import verify_archive
    from src.inference.artifacts import validated_stage
    from src.inference.cold09 import BASE, STAGE

    folder = smoke / STAGE
    archive = smoke / (STAGE + ".zip")
    info = validated_stage(folder, STAGE)
    verify_archive(archive, info)
    assert info["smoke"] and all(p["name"] == BASE for p in info["selection"].values())
    assert info["selection_sha256"] == sha256(folder / "selected_policy.json")
    assert not list(folder.glob("*.txt"))
    for split in read_json(folder / "baseline_metrics.json")["replay"].values():
        for row in split.values():
            assert row["identical_top10"] == row["queries"] > 0
            assert row["max_error_ndcg10"] == row["max_error_candidate_recall"] == 0
    rows = pd.read_parquet(folder / "experiment_results.parquet")
    assert (rows.short_cold_hits <= rows.pool_cold_hits).all()
    assert (rows.top10_cold_hits <= rows.short_cold_hits).all()
    assert set(rows[rows.split == "test"].policy) == {BASE}
    assert {"protected", "calibrated", "learned", "fast_learned"} <= set(rows.policy)
    checks = read_json(folder / "functional.json")
    assert all(v["valid"] for k, v in checks.items() if k != "onboarding")
    before = sha256(archive)
    run_notebook(STAGE + ".ipynb", smoke.parent / "inputs", smoke, None)
    assert before == sha256(archive)
    broken = tmp_path / "broken"
    shutil.copytree(folder, broken)
    (broken / "selected_policy.json").write_text("{}")
    with pytest.raises(ValueError, match="corrupt"):
        validated_stage(broken, STAGE)


def test_notebook09_opt_in_and_safe_rollback(smoke, release, monkeypatch):
    from src.artifacts import sha256
    from src.inference import cold09

    base, root = release
    engine = cold09.ReviewedEngine.from_artifacts(root, allow_smoke=True)
    folder = smoke / cold09.STAGE
    with pytest.raises(ValueError, match="digest"):
        engine.enable_reviewed(folder, "wrong")
    with pytest.raises(ValueError, match="Full matching"):
        engine.enable_reviewed(folder, sha256(folder / "manifest.json"))
    reference = base.recommend_similar(0)
    assert engine.recommend_similar(0) == reference
    engine.enabled = {"movie": (cold09.experiments("movie")[2], None)}
    assert engine.recommend_similar(0) == engine.recommend_similar(0)
    engine.rollback()
    assert engine.recommend_similar(0) == reference

    def faulty(*args, **kwargs):
        raise ValueError("fault injection")

    engine.enabled = {"movie": (cold09.experiments("movie")[2], None)}
    monkeypatch.setattr(cold09, "run_policy", faulty)
    with pytest.warns(RuntimeWarning, match="Restoring"):
        assert engine.recommend_similar(0) == reference
    assert not engine.enabled
