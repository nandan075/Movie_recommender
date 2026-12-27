import pytest
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError


@pytest.mark.parametrize("enabled,state", [(False, "pending"), (True, "missing")])
def test_health(tmp_path, enabled, state):
    with TestClient(create_app(Settings(artifact_dir=tmp_path, load_model=enabled))) as client:
        res = client.get("/health/live", headers={"x-request-id": "test_1"})
        assert res.json() == {"status": "live"} and res.headers["x-request-id"] == "test_1"
        info = client.get("/model/info").json()
        assert info == {"status": state, "ready": False, "version": None}
        ready = client.get("/health/ready")
        assert ready.status_code == 503 and ready.json() == info
        missing = client.get("/absent")
        assert missing.json()["requestId"] == missing.headers["x-request-id"]
        assert len(client.get("/openapi.json").json()["paths"]) == 5


def test_bad_config():
    with pytest.raises(ValidationError):
        Settings(ml_port=0)


def test_unusable_bundle(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with TestClient(create_app(Settings(artifact_dir=tmp_path, load_model=True))) as client:
        assert client.get("/model/info").json()["status"] == "error"
        assert client.get("/health/ready").status_code == 503
