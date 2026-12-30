import sys
from types import SimpleNamespace

import pandas as pd
import pytest

from cinematch import CineMatch, Interaction, hub


class FixtureEngine:
    config = {"version": "synthetic"}
    cold = [False, True, False]

    def __init__(self):
        self.base = SimpleNamespace(
            catalogue=pd.DataFrame(
                {
                    "movie_id": [0, 1, 2],
                    "title": ["An Interstellar Story", "Interstellar", "Interstellar Journey"],
                    "original_title": ["Orbit", "Interstellar", "Viaje"],
                    "year": [2016, 2014, None],
                    "original_language": ["en", "en", "es"],
                    "genres": [["Drama"], ["Science Fiction"], []],
                }
            )
        )

    def recommend_similar(self, movie_id, limit):
        return movie_id, limit

    def recommend_for_user(self, history, limit, user_id):
        return history, limit, user_id

    def recommend_for_new_user(self, **request):
        return request


@pytest.fixture
def model():
    return CineMatch(FixtureEngine())


def test_catalogue_search_orders_exact_prefix_and_substring(model):
    assert [item.movie_id for item in model.search_movies(" INTERSTELLAR ")] == [1, 2, 0]
    assert [item.movie_id for item in model.search_movies("viaje")] == [2]
    assert model.search_movies(".*") == []
    assert model.search_movies("Interstellar", top_k=1)[0].year == 2014
    assert model.get_movie(2).year is None
    assert model.get_movie(1).has_collaborative_training is False
    assert model.catalogue_size == 3 and model.version == "synthetic"


@pytest.mark.parametrize("value", [-1, 3, True, "1"])
def test_rejects_invalid_metadata_ids(model, value):
    with pytest.raises(ValueError, match="movie_id"):
        model.get_movie(value)


@pytest.mark.parametrize("query", ["", None, "x" * 201])
def test_rejects_invalid_search_query(model, query):
    with pytest.raises(ValueError, match="query"):
        model.search_movies(query)


@pytest.mark.parametrize("top_k", [0, 51, True])
def test_rejects_invalid_search_limit(model, top_k):
    with pytest.raises(ValueError, match="top_k"):
        model.search_movies("Interstellar", top_k)


def test_public_calls_delegate_to_frozen_engine(model):
    reference = Interaction(movie_id=0, rating=4.5, timestamp=1200000000)
    rows, limit, user_id = model.recommend_user(
        [reference, {"movie_id": 1, "rating": 5.0}], top_k=3, user_id=7
    )
    assert (limit, user_id) == (3, 7)
    assert rows[0] is reference
    assert type(rows[1]["timestamp"]) is int
    assert model.recommend_movie(1, 3) == (1, 3)
    assert model.recommend_user([]) == ([], 10, None)
    assert model.recommend_new_user(languages=["en"], top_k=1)["limit"] == 1


def test_missing_and_unapproved_artifacts_fail_before_engine_creation(tmp_path):
    with pytest.raises(FileNotFoundError, match="manifest.json"):
        CineMatch.from_artifacts(tmp_path)
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="reviewed Notebook 08"):
        CineMatch.from_artifacts(tmp_path)


@pytest.mark.parametrize("revision", ["main", "latest", "", "x" * 40, None])
def test_hub_requires_immutable_revision(tmp_path, revision):
    with pytest.raises(ValueError, match="commit SHA"):
        hub.model_directory("owner/model", revision, cache_dir=tmp_path)


def test_hub_checks_manifest_first_and_reuses_the_local_files(tmp_path, monkeypatch):
    revision = "c" * 40
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    calls = []

    def read_pin(path):
        calls.append("verify manifest")
        assert (path / "manifest.json").is_file()
        return {"artifacts": [{"filename": "stage/model.bin"}]}

    def get_manifest(repo_id, filename, *, revision):
        assert repo_id == "owner/model" and revision == "c" * 40 and filename == "manifest.json"
        calls.append("get manifest")
        return manifest

    def get_files(repo_id, *, revision, local_dir, allow_patterns, max_workers):
        assert repo_id == "owner/model" and revision == "c" * 40
        assert allow_patterns == ["stage/model.bin", "manifest.json"]
        assert max_workers == 2
        calls.append("get files")
        (local_dir / "stage").mkdir(parents=True)
        (local_dir / "stage/model.bin").touch()
        (local_dir / "manifest.json").write_text("{}")

    monkeypatch.setattr(hub, "approved", read_pin)
    monkeypatch.setitem(
        sys.modules,
        "huggingface_hub",
        SimpleNamespace(hf_hub_download=get_manifest, snapshot_download=get_files),
    )
    path = hub.model_directory("owner/model", revision, cache_dir=tmp_path)
    assert calls == ["get manifest", "verify manifest", "get files"]
    assert hub.model_directory("owner/model", revision, cache_dir=tmp_path) == path
    assert (
        hub.model_directory("owner/model", revision, cache_dir=tmp_path, local_files_only=True)
        == path
    )
    assert calls[-1] == "verify manifest" and calls.count("get files") == 1
