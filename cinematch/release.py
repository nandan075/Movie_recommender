"""Pin the deployment to the independently reviewed outputs, including all runtime digests."""

import hashlib
import json

REFERENCE = "a062e5f2190712c2395de3151cdc3f3d6e81d5679f1fd121c36dfc0fca27e1ad"
DEPLOYMENT = "8239f3fd70071687554c16c731d5d9fc2c85ea592a613cc34bc7166548855920"
COUNT = 1538596


def approved(root):
    info = json.loads((root / "manifest.json").read_text(encoding="utf8"))
    # The assembler rewrites the stage and the file list. Canonicalize JSON key
    # order so that line endings and indentation do not affect the pin.
    digest = hashlib.sha256(json.dumps(info, sort_keys=True).encode()).hexdigest()
    if digest != DEPLOYMENT or info["validation_manifest_sha256"] != REFERENCE:
        raise ValueError("Expected the reviewed Notebook 08 deployment manifest")
    return info


def validate_engine(engine, info):
    health = engine.health()
    if (
        health["smoke"]
        or not health["ready"]
        or health["version"] != info["version"]
        or health["movies"] != COUNT
        or health["semantic_rows"] != COUNT
        or engine.content.embeddings.shape != (COUNT, 384)
        or engine.factors.items.shape[1] != 64
        or engine.config["policy"] != "rollback"
        or engine.config["sparse_limit"] != 0
        or engine.config["replay_personal"]
    ):
        raise ValueError("Model shape or route mismatch")
