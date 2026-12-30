"""Validate the resolved local demo contract without emitting environment values."""

import argparse
import json
import re
import sys
from pathlib import Path


class InvalidDemo(ValueError):
    """An operator-facing failure with no resolved environment values."""


def only_mount(service, target):
    mounts = [v for v in service.get("volumes", []) if v.get("target") == target]
    if len(mounts) != 1 or mounts[0].get("type") != "bind" or not mounts[0].get("read_only"):
        raise InvalidDemo(f"Expected a read-only bind mount at {target}")
    return Path(mounts[0]["source"])


def validate(config, *, check_files=False, model_path=None):
    services = config["services"]
    if set(services) != {"proxy", "frontend", "backend", "db", "redis", "ml"}:
        raise InvalidDemo("Unexpected demo services")
    only_edge = [name for name, service in services.items() if service.get("ports")]
    if only_edge != ["proxy"] or any(service.get("network_mode") for service in services.values()):
        raise InvalidDemo("Only the proxy can publish ports")
    edge = services["proxy"]
    ports = {p["target"]: p for p in edge["ports"]}
    if (
        len(edge["ports"]) != 2
        or set(ports) != {80, 443}
        or any(
            p.get("host_ip") != "127.0.0.1"
            or p.get("protocol", "tcp") != "tcp"
            or not str(p.get("published", "")).isdigit()
            for p in ports.values()
        )
    ):
        raise InvalidDemo("Use explicit loopback HTTP and HTTPS ports")
    host = edge["environment"]["CM_HOST"]
    if host != "localhost":
        raise InvalidDemo("The local launcher requires CM_HOST=localhost")
    port = int(ports[443]["published"])
    if edge["environment"].get("CM_HTTPS_SUFFIX") != f":{port}":
        raise InvalidDemo("The proxy redirect must use the published HTTPS port")
    origin = f"https://{host}" if port == 443 else f"https://{host}:{port}"
    backend = services["backend"]["environment"]
    if (
        backend.get("ALLOWED_ORIGINS") != origin
        or backend.get("COOKIE_SECURE") != "true"
        or backend.get("NODE_ENV") != "production"
        or backend.get("TRUSTED_PROXY") != edge["networks"]["web"]["ipv4_address"]
    ):
        raise InvalidDemo("Require a same-origin HTTPS configuration with a trusted proxy")
    if (
        backend.get("WORKER_ENABLED") != "true"
        or backend.get("JOB_CONCURRENCY") != "1"
        or not 1 <= int(backend.get("ML_INFLIGHT_MAX", "0")) <= 3
        or not 50 <= int(backend.get("ML_TIMEOUT_MS", "0")) <= 10000
    ):
        raise InvalidDemo("Require BullMQ and a bounded model request budget")
    db_password = services["db"]["environment"]["POSTGRES_PASSWORD"]
    jwt_secret = backend["JWT_SECRET"]
    if not (
        re.fullmatch(r"[0-9a-f]{64}", db_password)
        and re.fullmatch(r"[0-9a-f]{64}", jwt_secret)
        and db_password != jwt_secret
    ):
        raise InvalidDemo("Create independent PostgreSQL and JWT secrets with openssl rand -hex 32")
    if (
        services["ml"]["environment"].get("LOAD_MODEL") != "true"
        or services["ml"]["environment"].get("APP_ENV") != "production"
        or services["frontend"]["build"]["args"].get("VITE_API_BASE_URL") != "/api/v1"
    ):
        raise InvalidDemo("Enable the production engine and the relative frontend API URL")
    if not config["networks"]["default"].get("internal") or any(
        set(services[name]["networks"]) != {"default"} for name in ("db", "redis", "ml")
    ):
        raise InvalidDemo("PostgreSQL, Redis and inference must use the private network")
    tls = only_mount(edge, "/etc/nginx/certs")
    model = only_mount(services["ml"], "/models")
    if model_path is not None and model != model_path:
        raise InvalidDemo("ARTIFACT_DIR must refer to the managed persistent model path")
    certificate = tls / "fullchain.pem"
    if check_files and not (
        certificate.is_file()
        and (tls / "privkey.pem").is_file()
        and (model / "manifest.json").is_file()
    ):
        raise InvalidDemo("The TLS pair and private model manifest must exist")
    return origin, certificate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", action="store_true")
    parser.add_argument("--model-path", type=Path)
    args = parser.parse_args()
    try:
        members = validate(json.load(sys.stdin), check_files=args.files, model_path=args.model_path)
        for member in members:
            print(member)
    except InvalidDemo as error:
        sys.exit(str(error))
    except (KeyError, TypeError, ValueError):
        sys.exit("Invalid demo configuration structure")


if __name__ == "__main__":
    main()
