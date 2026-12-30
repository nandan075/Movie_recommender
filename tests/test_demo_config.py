import copy
import json
import subprocess
import sys

import pytest

from scripts.demo_config import InvalidDemo, validate


@pytest.fixture
def config():
    def mount(target):
        return {"target": target, "source": "/tmp/demo", "type": "bind", "read_only": True}

    return {
        "networks": {"default": {"internal": True}},
        "services": {
            "proxy": {
                "environment": {"CM_HOST": "localhost", "CM_HTTPS_SUFFIX": ":8443"},
                "ports": [
                    {"target": 80, "host_ip": "127.0.0.1", "published": "8080"},
                    {"target": 443, "host_ip": "127.0.0.1", "published": "8443"},
                ],
                "networks": {"web": {"ipv4_address": "172.29.25.10"}},
                "volumes": [mount("/etc/nginx/certs")],
            },
            "backend": {
                "environment": {
                    "ALLOWED_ORIGINS": "https://localhost:8443",
                    "COOKIE_SECURE": "true",
                    "NODE_ENV": "production",
                    "TRUSTED_PROXY": "172.29.25.10",
                    "WORKER_ENABLED": "true",
                    "JOB_CONCURRENCY": "1",
                    "ML_INFLIGHT_MAX": "3",
                    "ML_TIMEOUT_MS": "7000",
                    "JWT_SECRET": "a" * 64,
                },
            },
            "db": {
                "environment": {"POSTGRES_PASSWORD": "b" * 64},
                "networks": {"default": None},
            },
            "redis": {"networks": {"default": None}},
            "ml": {
                "networks": {"default": None},
                "environment": {"LOAD_MODEL": "true", "APP_ENV": "production"},
                "volumes": [mount("/models")],
            },
            "frontend": {"build": {"args": {"VITE_API_BASE_URL": "/api/v1"}}},
        },
    }


def test_same_origin(config):
    origin, certificate = validate(config)
    assert origin == "https://localhost:8443"
    assert certificate.name == "fullchain.pem"


@pytest.mark.parametrize(
    "path, value",
    [
        (("proxy", "ports", 1, "host_ip"), "0.0.0.0"),
        (("proxy", "environment", "CM_HTTPS_SUFFIX"), ""),
        (("ml", "ports"), [{"target": 8000}]),
        (("backend", "environment", "ALLOWED_ORIGINS"), "https://other.example"),
        (("backend", "environment", "COOKIE_SECURE"), "false"),
        (("backend", "environment", "WORKER_ENABLED"), "false"),
        (("backend", "environment", "ML_TIMEOUT_MS"), "12000"),
        (("backend", "environment", "JWT_SECRET"), "b" * 64),
        (("ml", "volumes", 0, "read_only"), False),
        (("ml", "environment", "LOAD_MODEL"), "false"),
        (("redis", "networks"), {"web": None}),
        (("frontend", "build", "args", "VITE_API_BASE_URL"), "http://backend:3000/api/v1"),
    ],
)
def test_rejects_configuration_drift(config, path, value):
    target = config["services"]
    for component in path[:-1]:
        target = target[component]
    target[path[-1]] = value
    with pytest.raises(InvalidDemo):
        validate(config)


def test_cloud_model_mount_must_match_the_persistent_cache(config):
    from pathlib import Path

    validate(config, model_path=Path("/tmp/demo"))
    with pytest.raises(InvalidDemo, match="managed persistent model path"):
        validate(config, model_path=Path("/tmp/different"))


def test_prerequisites_are_checked_for_launch(config):
    with pytest.raises(InvalidDemo, match="TLS pair"):
        validate(config, check_files=True)


def test_cli_keeps_values_out_of_validation_errors(config):
    bad = copy.deepcopy(config)
    sensitive_value = "sensitive-test-value"
    bad["services"]["backend"]["environment"]["ML_TIMEOUT_MS"] = sensitive_value
    run = subprocess.run(
        [sys.executable, "-m", "scripts.demo_config"],
        input=json.dumps(bad),
        text=True,
        capture_output=True,
        check=False,
    )
    assert run.returncode == 1
    assert not run.stdout
    assert sensitive_value not in run.stderr
