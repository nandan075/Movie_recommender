"""Run Phase 1 checks against a dedicated migrated or empty test database."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

root = Path(__file__).resolve().parents[1]
npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
if not npm:
    raise SystemExit("Install npm first")
url = os.environ["TEST_DATABASE_URL"]
if not urlparse(url).path.endswith("_test") or os.environ.get("DATABASE_URL") == url:
    raise SystemExit("Supply a distinct TEST_DATABASE_URL ending in _test")
source = Path(os.environ["TEST_CATALOG"]).resolve()
if not (source / "manifest.json").is_file():
    raise SystemExit("Set TEST_CATALOG to the Notebook 01 smoke folder")
env = {**os.environ, "DATABASE_URL": url, "TEST_CATALOG": str(source), "NODE_ENV": "test"}


def run(directory, *args):
    subprocess.run(args, cwd=root / directory, env=env, check=True)


def pytest_suite(directory, *tests):
    with tempfile.TemporaryDirectory(dir=root / "artifacts") as scratch:
        run(
            directory,
            sys.executable,
            "-m",
            "pytest",
            *tests,
            "-q",
            "--basetemp",
            str(Path(scratch) / "pytest"),
        )


for app in ("backend", "frontend"):
    if app == "backend":
        run(app, npm, "run", "generate")
        run(app, npm, "run", "migrate")
        pytest_suite(
            ".", "scripts/test_database.py", "scripts/test_acceptance.py", "scripts/test_upgrade.py"
        )
    for script in ("lint", "typecheck", "build", "test"):
        run(app, npm, "run", script)
run(".", sys.executable, "-m", "ruff", "check", "scripts", "ml-service")
run(".", sys.executable, "-m", "ruff", "format", "--check", "scripts", "ml-service")
pytest_suite("ml-service")
