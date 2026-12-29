"""HTTP contract tests. No test double is used by the production loader."""

import time

import pytest
from app import main
from app.config import Settings
from app.release import approved
from fastapi.testclient import TestClient
from pydantic import ValidationError

SIM = "/recommendations/similar"
PERSONAL = "/recommendations/personal"


class Probe:
    def health(self):
        return dict(ready=True, smoke=False, movies=30, version="test-contract")

    def recommend_similar(self, movie_id, limit):
        return [
            dict(movie_id=2, rank=1, score=-0.2, strategy="similar", model_version="test-contract")
        ]

    def recommend_for_user(self, history, limit):
        return [] if history else self.recommend_similar(1, limit)


@pytest.fixture
def running(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text("{}")
    probe = Probe()
    loads = []

    def load(cfg):
        loads.append(cfg)
        return probe, dict(
            identity=dict(catalogue="a" * 64, preprocessing="b" * 64),
            selection=dict(movie="rollback", personal="sparse_0"),
        )

    monkeypatch.setattr(main, "load", load)
    app = main.create_app(Settings(artifact_dir=tmp_path, load_model=True, max_top_k=10))
    with TestClient(app) as client:
        yield client, probe
    assert len(loads) == 1 and app.state.engine is None


def test_pending_and_pin(tmp_path):
    (tmp_path / "manifest.json").write_text('{"stage":"cinematch","smoke":false}')
    with pytest.raises(ValueError):
        approved(tmp_path)
    with pytest.raises(ValidationError):
        Settings(max_top_k=51)
    with TestClient(main.create_app(Settings(load_model=False))) as c:
        assert c.post(SIM, json={"movie_id": 0}).status_code == 503
        assert c.post(PERSONAL, json={"history": []}).status_code == 503


def test_failed_warmup_keeps_predictions_unavailable(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text("{}")
    probe = Probe()
    calls = []

    def fail(history, limit):
        calls.append("personal")
        raise RuntimeError("warmup failed")

    monkeypatch.setattr(probe, "recommend_similar", lambda *a, **kw: calls.append("similar"))
    monkeypatch.setattr(probe, "recommend_for_user", fail)
    monkeypatch.setattr(main, "load", lambda cfg: (probe, {}))
    app = main.create_app(Settings(artifact_dir=tmp_path, load_model=True))
    with TestClient(app) as c:
        assert calls == ["similar", "personal"]
        assert c.get("/health/live").status_code == 200
        assert c.get("/health/ready").status_code == 503
        assert c.post(SIM, json={"movie_id": 0}).status_code == 503
        assert app.state.engine is None


def test_ready_and_order(running):
    c, _ = running
    assert c.get("/model/info").json()["warmup_ms"] >= 0
    assert c.get("/health/ready").json()["policies"]["personal"] == "sparse_0"
    r = c.post(SIM, json={"movie_id": 0}, headers={"X-Request-ID": "case.1"})
    assert r.status_code == 200 and r.headers["x-request-id"] == "case.1"
    assert r.json()["items"][0]["score"] == -0.2
    assert "inference" in r.headers["server-timing"]
    assert c.post(PERSONAL, json={"history": []}).json()["items"]
    assert (
        c.post(PERSONAL, json={"history": [{"movie_id": 0, "rating": 4, "timestamp": 1}]}).json()[
            "items"
        ]
        == []
    )


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        (SIM, {}, 422),
        (SIM, {"movie_id": -1}, 422),
        (SIM, {"movie_id": False}, 422),
        (SIM, {"movie_id": "0"}, 422),
        (SIM, {"movie_id": 30}, 404),
        (SIM, {"movie_id": 0, "limit": 11}, 422),
        (PERSONAL, {}, 422),
        (PERSONAL, {"history": [], "user_id": 1}, 422),
        (PERSONAL, {"history": [dict(movie_id=99, rating=4, timestamp=1)]}, 404),
        (PERSONAL, {"history": [dict(movie_id=0, rating=2.3, timestamp=1)]}, 422),
        (
            PERSONAL,
            {"history": [dict(movie_id=0, rating=4, timestamp=int(time.time()) + 3600)]},
            422,
        ),
    ],
)
def test_rejects(running, path, body, status):
    r = running[0].post(path, json=body)
    assert r.status_code == status and r.json()["requestId"] == r.headers["x-request-id"]


def test_rejects_invalid_engine_response(running, monkeypatch):
    c, probe = running
    assert c.post(SIM, json={"movie_id": 2}).status_code == 500
    monkeypatch.setattr(probe, "recommend_similar", lambda *a, **kwargs: [dict(score=float("nan"))])
    assert c.post(SIM, json={"movie_id": 0}).status_code == 500


def test_preferences_only_for_new_users(running, monkeypatch):
    client, probe = running
    calls = []
    monkeypatch.setattr(
        probe, "recommend_for_new_user", lambda **kw: calls.append(kw) or [], raising=False
    )
    payload = {"genres": ["action"], "languages": ["en"], "favorites": [0], "history": []}
    assert client.post(PERSONAL, json=payload).status_code == 200
    assert calls == [dict(genres=["action"], languages=["en"], favorites=[0], limit=10)]
    payload["history"] = [dict(movie_id=0, rating=4, timestamp=1)]
    assert client.post(PERSONAL, json=payload).status_code == 422
    assert len(calls) == 1
