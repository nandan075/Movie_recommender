import json
import os
import stat
import warnings
import zipfile
from contextlib import closing
from hashlib import sha256
from io import BytesIO
from urllib.error import HTTPError, URLError

import pytest

from scripts import drive_artifacts as drive


def revision(data):
    return drive.Revision("example-file", "12", len(data), sha256(data).hexdigest())


class Media(BytesIO):
    def __init__(self, data, status=200, **headers):
        super().__init__(data)
        self.status = status
        self.headers = headers


def test_private_revision_download_resumes(tmp_path):
    data = b"restored-at-the-pinned-offset"
    part = tmp_path / "archive.part"
    requests = []
    pauses = []

    def opener(request, timeout):
        requests.append((request.full_url, request.headers))
        assert timeout == 45
        if len(requests) == 1:
            return Media(data[:8])
        assert request.get_header("Range") == "bytes=8-"
        return Media(data[8:], 206, **{"Content-Range": f"bytes 8-{len(data) - 1}/{len(data)}"})

    drive.download(revision(data), part, lambda: "test-token", opener=opener, sleep=pauses.append)
    assert part.read_bytes() == data and pauses == [1]
    assert requests[0][0].endswith("/files/example-file/revisions/12?alt=media")
    assert requests[0][1]["Authorization"] == "Bearer test-token"


@pytest.mark.parametrize("code", [401, 403, 404])
def test_credentials_access_and_missing_file_fail_without_retry(tmp_path, code):
    def opener(request, timeout):
        raise HTTPError(request.full_url, code, "test", {}, BytesIO(b"{}"))

    with pytest.raises(drive.ArtifactError, match=f"HTTP {code}"):
        drive.download(
            revision(b"payload"),
            tmp_path / "part",
            lambda: "test-token",
            opener=opener,
            sleep=lambda _: pytest.fail("permanent error should not retry"),
        )


@pytest.mark.parametrize("code", [403, 429, 503])
def test_transient_http_retry(tmp_path, code):
    tries = []

    def opener(request, timeout):
        tries.append(None)
        if len(tries) == 1:
            payload = BytesIO(b'{"reason":"userRateLimitExceeded"}')
            raise HTTPError(request.full_url, code, "test", {}, payload)
        return Media(b"ok")

    path = tmp_path / "part"
    drive.download(revision(b"ok"), path, lambda: "test-token", opener=opener, sleep=lambda _: None)
    assert len(tries) == 2 and path.read_bytes() == b"ok"


def test_transfer_retry_is_bounded_and_partial_is_preserved(tmp_path):
    part = tmp_path / "part"
    part.write_bytes(b"pa")
    waits = []

    def opener(request, timeout):
        raise URLError("offline")

    with pytest.raises(drive.ArtifactError, match="incomplete"):
        drive.download(
            revision(b"payload"), part, lambda: "test-token", opener=opener, sleep=waits.append
        )
    assert waits == [1, 2, 4, 8]
    assert part.read_bytes() == b"pa"


def test_range_ignored_restarts_cleanly(tmp_path):
    part = tmp_path / "part"
    part.write_bytes(b"pa")
    drive.download(
        revision(b"payload"),
        part,
        lambda: "test-token",
        opener=lambda request, timeout: Media(b"payload"),
    )
    assert part.read_bytes() == b"payload"


def test_wrong_content_range_is_rejected(tmp_path):
    part = tmp_path / "part"
    part.write_bytes(b"p")
    with pytest.raises(drive.ArtifactError, match="Content-Range"):
        drive.download(
            revision(b"payload"),
            part,
            lambda: "test-token",
            opener=lambda req, timeout: Media(b"ayload", 206, **{"Content-Range": "bytes 0-5/7"}),
        )
    assert part.read_bytes() == b"p"


def test_incorrect_checksum_is_rejected(tmp_path):
    part = tmp_path / "part"
    with pytest.raises(drive.ArtifactError, match="SHA-256"):
        drive.download(
            revision(b"good"),
            part,
            lambda: "test-token",
            opener=lambda request, timeout: Media(b"evil"),
        )
    assert not part.exists()


def test_credentials_are_not_forwarded_to_redirects():
    with closing(BytesIO()) as stream:
        assert (
            drive.FixedOrigin().redirect_request(
                None, stream, 302, "test", {}, "https://other.example"
            )
            is None
        )


@pytest.fixture
def bundle(monkeypatch):
    payload = b"synthetic model fixture"
    manifest = {
        "version": drive.MODEL,
        "artifacts": [
            {
                "filename": "stage/model.bin",
                "bytes": len(payload),
                "sha256": sha256(payload).hexdigest(),
            }
        ],
    }
    trusted = json.dumps(manifest).encode()

    def approved(root):
        if (root / "manifest.json").read_bytes() != trusted:
            raise ValueError("Wrong fixture manifest")
        return manifest

    monkeypatch.setattr(drive, "approved", approved)
    monkeypatch.setattr(drive, "MODEL_BYTES", len(payload) + len(trusted))

    def create(*additions, manifest_bytes=trusted, model_bytes=payload):
        buf = BytesIO()
        with warnings.catch_warnings(), zipfile.ZipFile(buf, "w") as z:
            warnings.simplefilter("ignore", UserWarning)
            z.writestr("manifest.json", manifest_bytes)
            z.writestr("stage/model.bin", model_bytes)
            for name, data in additions:
                z.writestr(name, data)
        return buf.getvalue()

    return create


@pytest.mark.parametrize(
    "name", ["../escape", "/absolute", "a\\b", "stage/../escape", "stage/model.bin"]
)
def test_safe_extraction_rejects_paths_and_duplicates(tmp_path, bundle, name):
    root = tmp_path / "out"
    root.mkdir()
    archive = tmp_path / "bad.zip"
    # Inject raw backslashes because Windows normalizes them when creating ZipInfo.
    member = name.replace("\\", "/")
    raw = bundle((member, b"bad"))
    archive.write_bytes(raw.replace(member.encode(), name.encode()) if member != name else raw)
    with pytest.raises(drive.ArtifactError, match="unsafe"):
        drive.extract_model(archive, root)
    assert not list(root.iterdir())


def test_symlink_archive_member_is_rejected(tmp_path, bundle):
    root = tmp_path / "out"
    root.mkdir()
    archive = tmp_path / "bad.zip"
    link = zipfile.ZipInfo("symlink")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    archive.write_bytes(bundle((link, b"../../escape")))
    with pytest.raises(drive.ArtifactError, match="unsafe"):
        drive.extract_model(archive, root)


@pytest.mark.parametrize("problem", ["extra", "manifest", "model", "zip"])
def test_corrupt_and_unapproved_archives_are_rejected(tmp_path, bundle, problem):
    root = tmp_path / "out"
    root.mkdir()
    archive = tmp_path / "bad.zip"
    if problem == "extra":
        archive.write_bytes(bundle(("unexpected.txt", b"x")))
    elif problem == "manifest":
        archive.write_bytes(bundle(manifest_bytes=b"{}"))
    elif problem == "model":
        archive.write_bytes(bundle(model_bytes=b"x" * len(b"synthetic model fixture")))
    else:
        archive.write_bytes(b"invalid zip")
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        drive.extract_model(archive, root)


def transfer_bytes(data):
    def transfer(pin, partial, token, progress):
        drive.download(
            pin, partial, token, opener=lambda request, timeout: Media(data), progress=progress
        )

    return transfer


@pytest.mark.skipif(os.name != "posix", reason="Linux cache owner and file locks")
def test_real_cache_reuse_across_calls(tmp_path, bundle):
    data = bundle()
    root = tmp_path / "cache"
    active = drive.fetch(revision(data), root, lambda: "test-token", transfer=transfer_bytes(data))
    old = active.resolve()
    assert active.is_symlink() and (active / "stage/model.bin").is_file()
    assert (
        drive.fetch(
            revision(data), root, lambda: pytest.fail("offline restart used credentials")
        ).resolve()
        == old
    )


@pytest.mark.skipif(os.name != "posix", reason="Linux cache owner and file locks")
def test_failed_revision_keeps_previous_catalogue(tmp_path):
    root = tmp_path / "cache"
    first = b"verified synthetic catalogue"
    active = drive.fetch(
        revision(first), root, lambda: "test", kind="catalogue", transfer=transfer_bytes(first)
    )
    prior = active.resolve()
    assert (active / "complete").read_text().strip() == "export-catalogue"
    with pytest.raises(drive.ArtifactError, match="SHA-256"):
        drive.fetch(
            revision(b"new"),
            root,
            lambda: "test",
            kind="catalogue",
            transfer=transfer_bytes(b"bad"),
        )
    assert active.resolve() == prior and (active / "database.dump").read_bytes() == first


@pytest.mark.skipif(os.name != "posix", reason="Linux cache owner and file locks")
def test_simultaneous_transfer_fails_before_credentials(tmp_path, bundle):
    data = bundle()
    root = tmp_path / "cache"
    root.mkdir(mode=0o700)
    with (
        drive.cache_lock(root),
        pytest.raises(drive.ArtifactError, match="Another artifact transfer"),
    ):
        drive.fetch(revision(data), root, lambda: pytest.fail("second process reached credentials"))


@pytest.mark.parametrize("file_id", ["../bad", "a?alt=", "https://other.example", ""])
def test_revision_id_cannot_alter_the_google_api_origin(file_id):
    with pytest.raises(drive.ArtifactError, match="pinned"):
        drive.Revision(file_id, "1", 3, "a" * 64)
