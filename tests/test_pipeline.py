"""Local CPU smoke tests using a deliberately small multilingual fixture."""
import ast
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import types
import zipfile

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
    assert len(list(original.glob("*.ipynb"))) == 4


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
    for earlier, later in zip(chunks, chunks[1:]):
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
