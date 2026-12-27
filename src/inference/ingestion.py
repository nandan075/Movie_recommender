"""Offline semantic sidecar for new catalogue rows. Never mutate the frozen indexes."""
from pathlib import Path
from types import SimpleNamespace
import re
import unicodedata

import faiss
import numpy as np

from src.artifacts import read_json, sha256, write_json
from src.inference.artifacts import verify
from src.models.content import movie_text
from src.evaluation.protocol import Query, top_ids


def clean(text):
    if not isinstance(text, str):
        raise ValueError("Expected string metadata")
    return " ".join(unicodedata.normalize("NFC", text).split())


def normalize(row):
    if not isinstance(row, dict) or not re.fullmatch(r"(tmdb|ml):[1-9][0-9]*", str(row.get("key", ""))):
        raise ValueError("Supply a canonical tmdb:ID or ml:ID key")
    result = {key: clean(row.get(key, "")) for key in ("key", "title", "original_title", "overview")}
    if not result["title"]:
        raise ValueError("A title is required")
    for name in ("genres", "keywords", "directors", "cast", "tags"):
        values = row.get(name, [])
        if not isinstance(values, list):
            raise ValueError(f"{name} must be a list")
        result[name] = list(dict.fromkeys(v for v in map(clean, values) if v))
    return result


def build_sidecar(engine, movies, destination, *, encoder=None):
    """Supply the entire ordered additions list for this offline snapshot."""
    dest = Path(destination)
    if dest.exists():
        raise FileExistsError(dest)
    rows = [normalize(r) for r in movies]
    if len({r["key"] for r in rows}) != len(rows):
        raise ValueError("Duplicate canonical keys")
    base = engine.base.catalogue
    wanted = {r["key"] for r in rows}
    existing = base[base.key.isin(wanted)]
    mapping = dict(zip(existing.key, map(int, existing.movie_id)))
    additions = [row for row in rows if row["key"] not in mapping]
    if not additions:
        return mapping
    cfg = engine.config["encoder"]
    if encoder is None:
        from sentence_transformers import SentenceTransformer
        encoder = SentenceTransformer(cfg["encoder_id"], revision=cfg["encoder_revision"], device="cpu")
    encoder.max_seq_length = cfg["max_seq_length"]
    texts = [movie_text(SimpleNamespace(**row)) for row in additions]
    matrix = np.asarray(encoder.encode(texts, batch_size=cfg["encode_batch_size"], normalize_embeddings=True,
                                       convert_to_numpy=True, show_progress_bar=False), dtype=np.float32)
    if (matrix.shape != (len(additions), engine.engine.embeddings.shape[1]) or
            not np.isfinite(matrix).all() or (np.linalg.norm(matrix, axis=1) < 1e-6).any()):
        raise ValueError("Invalid new embeddings")
    matrix = np.ascontiguousarray(matrix / np.linalg.norm(matrix, axis=1, keepdims=True))
    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)
    dest.mkdir(parents=True)
    faiss.write_index(index, str(dest / "additions.faiss"))
    for i, row in enumerate(additions, len(base)):
        row["movie_id"] = i
        mapping[row["key"]] = i
    write_json(dest / "additions.json", additions)
    write_json(dest / "manifest.json", dict(version=engine.config["version"], base=len(base),
               artifacts=[dict(filename=f.name, bytes=f.stat().st_size, sha256=sha256(f))
                          for f in sorted(dest.iterdir())]))
    return mapping


class SemanticSnapshot:
    """Only publish released, eligible rows. This offline search has no temporal evaluation role."""
    def __init__(self, engine, path):
        path = Path(path)
        info = read_json(path / "manifest.json")
        self.engine, self.base = engine, len(engine.cold)
        if info["version"] != engine.config["version"] or info["base"] != self.base:
            raise ValueError("Sidecar belongs to a different bundle")
        verify(path, info["artifacts"])
        self.rows = read_json(path / "additions.json")
        self.index = faiss.read_index(str(path / "additions.faiss"))
        if self.index.ntotal != len(self.rows) or self.index.d != engine.engine.embeddings.shape[1]:
            raise ValueError("Incompatible semantic sidecar")

    def neighbors(self, movie_id, limit=10):
        limit = self.engine._limit(limit)
        if type(movie_id) is not int or not 0 <= movie_id < self.base + self.index.ntotal:
            raise ValueError("Unknown movie")
        vector = (self.engine.engine.embeddings[movie_id] if movie_id < self.base
                  else self.index.reconstruct(movie_id - self.base))
        with self.engine.lock:
            ids, scores = self.engine.engine.semantic(Query(-1), vector, limit + 1)
        extra, rows = self.index.search(vector[None, :], min(limit + 1, self.index.ntotal))
        ids, scores = np.r_[ids, rows[0] + self.base], np.r_[scores, extra[0]]
        keep = ids != movie_id
        return top_ids(ids[keep], scores[keep], limit).tolist()
