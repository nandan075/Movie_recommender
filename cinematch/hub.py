"""Private or public Hub distribution over the official, revision-pinned client."""

import hashlib
import os
import re
from pathlib import Path

from cinematch.release import approved


def model_directory(repo_id, revision, *, cache_dir=None, local_files_only=False):
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("revision must be the full lowercase model repository commit SHA")
    if not isinstance(repo_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_][A-Za-z0-9_.-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", repo_id
    ):
        raise ValueError("repo_id must be a Hugging Face model repo in owner/name form")
    base = Path(cache_dir or os.getenv("CINEMATCH_CACHE", Path.home() / ".cache" / "cinematch"))
    directory = base / hashlib.sha256(repo_id.encode()).hexdigest() / revision
    if local_files_only or (directory / "manifest.json").is_file():
        # A download may be interrupted after the manifest. Reuse only complete file sets.
        if local_files_only:
            return directory
        manifest = approved(directory)
        if all((directory / row["filename"]).is_file() for row in manifest["artifacts"]):
            return directory
    try:
        from huggingface_hub import hf_hub_download, snapshot_download
    except ImportError as error:
        raise ImportError("Install CineMatch with the hub extra for remote artifacts") from error

    manifest_file = Path(hf_hub_download(repo_id, "manifest.json", revision=revision))
    manifest = approved(manifest_file.parent)
    # local_dir materializes regular files instead of the Hub snapshot's blob symlinks.
    snapshot_download(
        repo_id,
        revision=revision,
        local_dir=directory,
        allow_patterns=[row["filename"] for row in manifest["artifacts"]] + ["manifest.json"],
        max_workers=2,
    )
    return directory
