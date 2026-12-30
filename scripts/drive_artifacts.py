"""Stage immutable private Drive revisions for the Linux deployment host."""

import argparse
import http.client
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import time
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from scripts.release08 import approved, digest

MODEL = "cinematch-08-ecc3331475380f9d"
MODEL_BYTES = 5_523_289_381
BLOCK = 1024 * 1024
API = "https://www.googleapis.com/drive/v3"
SCOPE = "https://www.googleapis.com/auth/drive.readonly"


class ArtifactError(ValueError):
    """A diagnostic that can be shown without printing private configuration."""


class RetryTransfer(Exception):
    pass


@dataclass(frozen=True)
class Revision:
    file_id: str
    revision_id: str
    size: int
    sha256: str

    def __post_init__(self):
        if not (
            re.fullmatch(r"[A-Za-z0-9_-]{1,200}", self.file_id)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,200}", self.revision_id)
            and type(self.size) is int
            and self.size > 0
            and re.fullmatch(r"[0-9a-f]{64}", self.sha256)
        ):
            raise ArtifactError("Expected a pinned Drive file ID, revision, byte count and SHA-256")

    @property
    def url(self):
        return f"{API}/files/{self.file_id}/revisions/{self.revision_id}?alt=media"


class FixedOrigin(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never forward an OAuth bearer token to an unexpected origin.
        return None


def private_json(path):
    with path.open(encoding="utf-8") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ArtifactError("Private configuration and credential files must be owner-only")
        return json.load(f)


def drive_token(path):
    data = private_json(path)
    try:
        from google.auth.exceptions import RefreshError, TransportError
        from google.auth.transport.requests import Request as RefreshRequest
        from google.oauth2.credentials import Credentials
        from google.oauth2.service_account import Credentials as ServiceCredentials
    except ImportError:
        raise ArtifactError("Install the separate Drive client requirements") from None

    if data.get("type") == "authorized_user":
        credentials = Credentials.from_authorized_user_info(data, scopes=[SCOPE])
    elif data.get("type") == "service_account":
        if data.get("token_uri") != "https://oauth2.googleapis.com/token":
            raise ArtifactError("Unexpected service-account token endpoint")
        credentials = ServiceCredentials.from_service_account_info(data, scopes=[SCOPE])
    else:
        raise ArtifactError("Use a Google authorized-user or service-account credential file")

    refresh = RefreshRequest()

    def refresh_request(*args, **kwargs):
        return refresh(*args, **{**kwargs, "timeout": 45})

    def token():
        if not credentials.valid:
            try:
                credentials.refresh(refresh_request)
            except TransportError:
                raise RetryTransfer from None
            except RefreshError as error:
                if error.retryable:
                    raise RetryTransfer from None
                raise ArtifactError("Google denied credential refresh") from None
        if not credentials.token:
            raise ArtifactError("Google returned no access token")
        return credentials.token

    return token


def download(revision, partial, token, *, opener=None, sleep=time.sleep, progress=print):
    opened = opener or build_opener(FixedOrigin()).open
    for attempt in range(5):
        offset = partial.stat().st_size if partial.exists() else 0
        if offset == revision.size:
            break
        if offset > revision.size:
            raise ArtifactError("Invalid partial download length")
        try:
            headers = {"Authorization": f"Bearer {token()}", "Accept-Encoding": "identity"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            with opened(Request(revision.url, headers=headers), timeout=45) as response:
                if response.status == 206:
                    bounds = f"bytes {offset}-{revision.size - 1}/{revision.size}"
                    if response.headers.get("Content-Range") != bounds:
                        raise ArtifactError("Drive returned an unexpected Content-Range")
                elif response.status == 200:
                    offset = 0
                else:
                    raise ArtifactError("Unexpected Drive media response")
                length = response.headers.get("Content-Length")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise ArtifactError("Unexpected Drive media encoding")
                if length is not None and length != str(revision.size - offset):
                    raise ArtifactError("Drive media length differs from the pinned revision")
                written = offset
                next_update = written
                with partial.open("ab" if offset else "wb") as f:
                    while chunk := response.read(BLOCK):
                        written += len(chunk)
                        if written > revision.size:
                            raise ArtifactError("Drive sent more bytes than the pinned revision")
                        f.write(chunk)
                        if written >= next_update or written == revision.size:
                            progress(f"Transferred {written:,}/{revision.size:,} bytes")
                            next_update = written + 32 * BLOCK
                    f.flush()
                    os.fsync(f.fileno())
                if written == revision.size:
                    break
        except HTTPError as error:
            with error:
                retryable = error.code in {408, 429, 500, 502, 503, 504}
                if error.code == 403:
                    payload = error.read(16 * 1024)
                    retryable = any(
                        reason in payload
                        for reason in (b'"rateLimitExceeded"', b'"userRateLimitExceeded"')
                    )
                if not retryable:
                    raise ArtifactError(f"Drive media access failed (HTTP {error.code})") from None
        except (RetryTransfer, URLError, TimeoutError, ConnectionError, http.client.IncompleteRead):
            pass
        if attempt < 4:
            sleep(2**attempt)
    if not partial.is_file() or partial.stat().st_size != revision.size:
        raise ArtifactError("Transfer incomplete after retries. Run again to resume")
    if digest(partial) != revision.sha256:
        partial.unlink()
        raise ArtifactError("Downloaded archive SHA-256 differs from the approved checksum")


def safe_name(name):
    path = PurePosixPath(name)
    return (
        not path.is_absolute()
        and path.as_posix() == name
        and all(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part) for part in path.parts)
        and name != "."
    )


def model_files(root):
    if (root / "manifest.json").is_symlink():
        raise ArtifactError("Symlinked model manifest")
    manifest = approved(root)
    if manifest["version"] != MODEL:
        raise ArtifactError("Wrong model identity")
    return {row["filename"]: row for row in manifest["artifacts"]}


def check_file(path, row):
    if path.stat().st_size != row["bytes"] or digest(path) != row["sha256"]:
        raise ArtifactError(f"Artifact integrity check failed for {path.name}")


def verify_model(root):
    rows = model_files(root)
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ArtifactError("Unexpected filesystem entry in model")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
    if actual != rows.keys() | {"manifest.json"}:
        raise ArtifactError("Model directory differs from the approved manifest")
    for name, row in rows.items():
        check_file(root / name, row)


def extract_model(archive, root):
    with zipfile.ZipFile(archive) as z:
        items = z.infolist()
        names = {item.filename: item for item in items}
        if len(names) != len(items) or any(
            item.orig_filename != item.filename
            or not safe_name(item.filename)
            or stat.S_IFMT(item.external_attr >> 16) not in (0, stat.S_IFREG)
            for item in items
        ):
            raise ArtifactError("ZIP contains duplicate or unsafe paths or member types")
        manifest = names.get("manifest.json")
        if manifest is None or not 0 < manifest.file_size <= BLOCK:
            raise ArtifactError("ZIP must contain a bounded manifest.json")
        (root / "manifest.json").write_bytes(z.read(manifest))
        rows = model_files(root)
        if names.keys() != rows.keys() | {"manifest.json"}:
            raise ArtifactError("ZIP members differ from the approved manifest")
        for name, row in rows.items():
            item = names[name]
            if item.file_size != row["bytes"]:
                raise ArtifactError("ZIP member size differs from the approved manifest")
            output = root / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, output.open("xb") as dst:
                shutil.copyfileobj(src, dst, BLOCK)
            check_file(output, row)


@contextmanager
def cache_lock(root):
    try:
        import fcntl
    except ImportError:
        raise ArtifactError("The artifact cache requires Linux file locks") from None
    with (root / ".lock").open("ab") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ArtifactError("Another artifact transfer is active on this cache") from None
        yield


def verify_catalogue(root, revision):
    if (root / "complete").read_text().strip() != "export-catalogue":
        raise ArtifactError("Expected a catalogue-only backup")
    if (root / "checksum").read_text().strip() != revision.sha256:
        raise ArtifactError("Catalogue backup checksum metadata differs")
    check_file(root / "database.dump", {"bytes": revision.size, "sha256": revision.sha256})


def fetch(revision, root, token, *, kind="model", transfer=download, progress=print):
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o077:
        raise ArtifactError("Use a private owner-only cache directory on persistent disk")
    current = root / "current"
    with cache_lock(root):
        if current.is_symlink():
            active = current.resolve()
            if active.parent == root.resolve() and active.name.startswith("release-"):
                try:
                    if kind == "model":
                        verify_model(active)
                    else:
                        verify_catalogue(active, revision)
                except (OSError, ValueError, KeyError):
                    pass
                else:
                    progress("Reusing verified local artifacts")
                    return current
        elif current.exists():
            raise ArtifactError("Expected current to be a managed release symlink")
        partial = root / f"{revision.sha256}.part"
        if partial.is_symlink() or (partial.exists() and not partial.is_file()):
            raise ArtifactError("Invalid partial file in the private cache")
        needed = revision.size - (partial.stat().st_size if partial.exists() else 0)
        if kind == "model":
            needed += MODEL_BYTES
        if shutil.disk_usage(root).free < needed:
            raise ArtifactError("Insufficient persistent disk for download and activation")
        transfer(revision, partial, token, progress=progress)
        with tempfile.TemporaryDirectory(prefix="staging-", dir=root) as work:
            stage = Path(work) / "bundle"
            stage.mkdir()
            if kind == "model":
                extract_model(partial, stage)
                for path in stage.rglob("*"):
                    path.chmod(0o755 if path.is_dir() else 0o644)
                stage.chmod(0o755)
            else:
                # Link the already verified dump without allocating a second copy.
                os.link(partial, stage / "database.dump")
                (stage / "checksum").write_text(revision.sha256 + "\n")
                (stage / "complete").write_text("export-catalogue\n")
            release = root / ("release-" + Path(work).name.removeprefix("staging-"))
            stage.rename(release)
            link = Path(work) / "current"
            link.symlink_to(release.name, target_is_directory=True)
            link.replace(current)
        partial.unlink()
        progress("Activated the validated artifact release")
        return current


def pack_model(root, output):
    verify_model(root)
    with tempfile.TemporaryDirectory(dir=output.parent) as directory:
        tmp = Path(directory) / "model.zip"
        with zipfile.ZipFile(tmp, "x", compression=zipfile.ZIP_STORED) as z:
            for name in sorted(model_files(root).keys() | {"manifest.json"}):
                z.write(root / name, name)
        os.link(tmp, output)
    print(f"{output.stat().st_size} bytes SHA-256 {digest(output)}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    pack = commands.add_parser("pack-model")
    pack.add_argument("source", type=Path)
    pack.add_argument("archive", type=Path)
    get = commands.add_parser("fetch")
    get.add_argument("config", type=Path)
    get.add_argument("kind", choices=["model", "catalogue"])
    get.add_argument("cache", type=Path)
    verify = commands.add_parser("verify-model")
    verify.add_argument("source", type=Path)
    args = cli.parse_args()
    try:
        if args.action == "pack-model":
            pack_model(args.source, args.archive)
        elif args.action == "verify-model":
            verify_model(args.source)
            print(f"Verified {MODEL}")
        else:
            config = private_json(args.config)
            revision = Revision(**config[args.kind])
            # A valid persistent cache is usable without a network credential or client installed.
            credential = None

            def token():
                nonlocal credential
                if credential is None:
                    credential = drive_token(Path(config["credentials"]))
                return credential()

            fetch(revision, args.cache, token, kind=args.kind)
    except ArtifactError as error:
        sys.exit(str(error))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        sys.exit(
            "Artifact operation failed. Check the private configuration, approved release and disk"
        )


if __name__ == "__main__":
    os.umask(0o077)
    main()
