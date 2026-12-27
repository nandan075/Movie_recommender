"""Multilingual inference, resumable embeddings, FAISS and sparse TF-IDF."""
import gc
import shutil

import faiss
import numpy as np
import scipy.sparse as sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from tqdm.auto import tqdm

from src.artifacts import read_json, write_json
from src.data.preprocess import validate_catalogue
from src.evaluation.protocol import eligible, top_ids


def movie_text(row):
    title = row.original_title or row.title
    fields = [title]
    if row.title != title:
        fields.append(row.title)
    for name in ("genres", "keywords", "directors", "cast", "tags"):
        values = getattr(row, name)
        if len(values):
            fields.append(f"{name}: " + ", ".join(values[:5]))
    # Keep informative fields early because the encoder truncates long texts.
    fields.append(row.overview)
    return "\n".join(value for value in fields if value)


def texts_for(catalogue):
    return [movie_text(row) for row in tqdm(catalogue.itertuples(index=False), total=len(catalogue),
                                           desc="Catalogue text")]


def get_device(torch, require_gpu=False):
    if torch.cuda.is_available():
        free, total = torch.cuda.mem_get_info()
        print(f"{torch.cuda.get_device_name()}: {free / 2**30:.2f} / {total / 2**30:.2f} GiB free")
        if free >= 1024 ** 3:
            return "cuda"
        raise RuntimeError("Less than 1 GiB of GPU memory is free. Restart the session and retry.")
    if require_gpu:
        raise RuntimeError("Enable a GPU accelerator in the Kaggle Notebook settings.")
    print("Using CPU")
    return "cpu"


def encode(texts, path, config, identity, encoder=None):
    import torch

    if encoder is None:
        from sentence_transformers import SentenceTransformer
        device = get_device(torch, config["require_gpu"] and not config["smoke"])
        encoder = SentenceTransformer(config.get("encoder_path") or config["encoder_id"],
                                      device=device, revision=config.get("encoder_revision"))
        encoder.max_seq_length = config["max_seq_length"]
        if device == "cuda" and config["mixed_precision"]:
            encoder.half()
    dim = encoder.get_sentence_embedding_dimension()
    if not dim:
        raise ValueError("Encoder failed to report its embedding dimension.")
    output = path / "embeddings.npy"
    state_path = path / "embedding_progress.json"
    signature = dict(identity=identity, dim=dim, encoder=config["encoder_id"],
                     revision=config.get("encoder_revision"), source=config.get("encoder_path"),
                     maximum=config["max_seq_length"], mixed=config["mixed_precision"])
    state = read_json(state_path) if config["resume"] and state_path.is_file() else {}
    if output.is_file() and state.get("signature") == signature:
        matrix = np.load(output, mmap_mode="r+")
        start = state["rows"]
        if matrix.shape != (len(texts), dim) or matrix.dtype != np.float32 or not 0 <= start <= len(texts):
            raise ValueError("Invalid embedding checkpoint. Disable resume to rebuild.")
    else:
        if shutil.disk_usage(path).free < 4 * len(texts) * dim + 128 * 2**20:
            raise OSError("Insufficient disk for embeddings.")
        matrix = np.lib.format.open_memmap(output, mode="w+", shape=(len(texts), dim), dtype=np.float32)
        start = 0
        write_json(state_path, dict(signature=signature, rows=0))
    chunk = config["encode_chunk_rows"]
    for offset in tqdm(range(start, len(texts), chunk), desc="Embedding chunks"):
        stop = min(offset + chunk, len(texts))
        try:
            values = encoder.encode(texts[offset:stop], batch_size=config["encode_batch_size"],
                                    convert_to_numpy=True, normalize_embeddings=True,
                                    show_progress_bar=False)
        except torch.cuda.OutOfMemoryError as error:
            raise RuntimeError("Lower encode_batch_size and rerun with resume enabled.") from error
        values = np.asarray(values, dtype=np.float32)
        norms = np.linalg.norm(values, axis=1)
        if values.shape != (stop - offset, dim) or not np.isfinite(values).all() or np.any(norms < 1e-6):
            raise ValueError("Encoder returned invalid vectors.")
        matrix[offset:stop] = values / norms[:, None]
        matrix.flush()
        write_json(state_path, dict(signature=signature, rows=stop))
    return matrix


def build_index(matrix, path, config):
    faiss.omp_set_num_threads(config["threads"])
    n, dim = matrix.shape
    if n < config["ivf_min_rows"]:
        index = faiss.IndexFlatIP(dim)
    else:
        nlist = min(config["ivf_lists"], n // 40, config["ivf_train_rows"] // 40)
        if nlist < 2:
            raise ValueError("IVF requires at least two lists with enough training rows.")
        index = faiss.IndexIVFFlat(faiss.IndexFlatIP(dim), dim, nlist, faiss.METRIC_INNER_PRODUCT)
        index.cp.seed = config["seed"]
        index.nprobe = min(config["ivf_probes"], nlist)
        rng = np.random.default_rng(config["seed"])
        sample = rng.choice(n, min(n, config["ivf_train_rows"]), replace=False)
        index.train(np.ascontiguousarray(matrix[sample]))
    step = config["encode_chunk_rows"]
    for offset in tqdm(range(0, n, step), desc="FAISS add"):
        index.add(np.ascontiguousarray(matrix[offset:offset + step]))
    if index.ntotal != n or index.d != dim:
        raise ValueError("FAISS index does not match embedding rows.")
    faiss.write_index(index, str(path / "semantic.faiss"))
    return index


class Content:
    def __init__(self, embeddings, index, tfidf, release):
        self.embeddings = embeddings
        self.index = index
        self.tfidf = tfidf
        self.release = release
        if (index.ntotal != len(embeddings) or index.d != embeddings.shape[1]
                or tfidf.shape[0] != len(embeddings) or len(release) != len(embeddings)):
            raise ValueError("Incompatible embedding, FAISS, TF-IDF or catalogue rows.")

    @classmethod
    def load(cls, path, catalogue, release, threads):
        validate_catalogue(catalogue)
        faiss.omp_set_num_threads(threads)
        ids = np.load(path / "embedding_movie_ids.npy", allow_pickle=False)
        if not np.array_equal(ids, catalogue.movie_id.to_numpy()):
            raise ValueError("Content movie IDs do not match the catalogue.")
        return cls(np.load(path / "embeddings.npy", mmap_mode="r"),
                   faiss.read_index(str(path / "semantic.faiss")),
                   sparse.load_npz(path / "tfidf.npz").tocsr(), release)

    def semantic_profile(self, query):
        if not query.anchors:
            return None
        vector = self.embeddings[list(query.anchors)].mean(axis=0)
        return vector / max(np.linalg.norm(vector), 1e-12)

    def lexical_profile(self, query):
        if not query.anchors:
            return None
        vector = sparse.csr_matrix(self.tfidf[list(query.anchors)].sum(axis=0))
        norm = np.linalg.norm(vector.data)
        if norm:
            vector.data /= norm
        return vector

    def semantic_candidates(self, query, k):
        profile = self.semantic_profile(query)
        if profile is None:
            return np.empty(0, np.int32)
        # Extra neighbors allow for watched and availability filters.
        limit = min(len(self.embeddings), max(k * 4, k + len(query.seen) + len(query.anchors)))
        _, indexes = self.index.search(profile[None, :], limit)
        ids = indexes[0][indexes[0] >= 0]
        return ids[eligible(ids, query, self.release)][:k].astype(np.int32)

    def lexical_candidates(self, query, k):
        profile = self.lexical_profile(query)
        if profile is None:
            return np.empty(0, np.int32)
        scores = (self.tfidf @ profile.T).tocoo()
        valid = eligible(scores.row, query, self.release)
        return top_ids(scores.row[valid], scores.data[valid], k)

    def semantic_subset(self, query, subset, k):
        """Find opposite-source neighbors when the global pool contains none."""
        profile = self.semantic_profile(query)
        if profile is None:
            return np.empty(0, np.int32)
        best = np.empty(0, np.int32)
        for offset in range(0, len(subset), 4096):
            ids = subset[offset:offset + 4096]
            ids = ids[eligible(ids, query, self.release)]
            ids = np.r_[best, ids]
            best = top_ids(ids, self.embeddings[ids] @ profile, k)
        return best


def build_content(catalogue, path, config, identity, release, lexical_cutoff, encoder=None):
    validate_catalogue(catalogue)
    texts = texts_for(catalogue)
    matrix = encode(texts, path, config, identity, encoder)
    # Build and persist TF-IDF before fitting the index to keep peak RAM lower.
    vectorizer = TfidfVectorizer(max_features=config["tfidf_features"], dtype=np.float32,
                                 token_pattern=r"(?u)\b\w+\b", sublinear_tf=True)
    lexical_fit_ids = np.flatnonzero(release <= lexical_cutoff)
    if not len(lexical_fit_ids):
        raise ValueError("No prior-release or undated titles are available to fit TF-IDF.")
    vectorizer.fit(texts[index] for index in tqdm(lexical_fit_ids, desc="Fit TF-IDF on prior releases"))
    parts = [vectorizer.transform(texts[left:left + config["encode_chunk_rows"]])
             for left in tqdm(range(0, len(texts), config["encode_chunk_rows"]), desc="Transform TF-IDF")]
    features = sparse.vstack(parts, format="csr")
    sparse.save_npz(path / "tfidf.npz", features)
    dims = int(features.shape[1])
    del texts, vectorizer, features, parts
    gc.collect()
    index = build_index(matrix, path, config)
    del index
    config_out = {k: config.get(k) for k in ("encoder_id", "encoder_revision", "encoder_path",
                                            "max_seq_length", "mixed_precision", "ivf_lists",
                                            "ivf_probes", "tfidf_features")}
    config_out.update(dim=int(matrix.shape[1]), tfidf_actual_features=dims, tfidf_fit_cutoff=lexical_cutoff,
                      tfidf_fit_rows=len(lexical_fit_ids),
                      pretrained_inference=True, normalization="l2", metric="cosine")
    write_json(path / "encoder_config.json", config_out)
    np.save(path / "embedding_movie_ids.npy", catalogue.movie_id.to_numpy(dtype=np.int32), allow_pickle=False)
    return Content.load(path, catalogue, release, config["threads"])
