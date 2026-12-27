"""Bounded retrieval, canonical IDs and feature inputs for Notebook 06."""
from collections import OrderedDict
from dataclasses import dataclass
import time
import zlib

import faiss
import numpy as np
import pandas as pd

from src.evaluation.protocol import eligible, top_ids
from src.ranking.optimized_retrieval import EMPTY, EMPTY_SCORES, SourceLists


FIELDS = {"genres": (6, 2.0), "keywords": (8, 1.5), "cast": (5, 1.0),
          "directors": (3, 1.8), "original_language": (1, 0.4), "countries": (3, 0.6)}
SOURCE_WEIGHT = {"popularity": 2.0, "semantic": 1.0, "mf_user": 1.3, "mf_item": 1.2,
                 "recent_cf": 1.3, "cooccurrence": 1.7, "metadata": 0.6,
                 "genre_pop": 0.8, "language_pop": 0.7, "profile": 1.1}
METHODS = ("weighted", "rrf", "weighted_rrf", "quota", "adaptive")
PORTFOLIOS = {
    "core": ("popularity", "semantic", "mf_user", "mf_item", "cooccurrence"),
    "conditioned": ("popularity", "mf_user", "recent_cf", "cooccurrence", "genre_pop", "language_pop"),
    "content": ("popularity", "semantic", "mf_item", "cooccurrence", "metadata", "profile"),
    "global_cf": ("popularity", "mf_user", "mf_item", "cooccurrence"),
}
EMPTY_RESULT = (EMPTY, EMPTY_SCORES)


@dataclass
class History:
    movies: np.ndarray
    timestamps: np.ndarray
    ratings: np.ndarray


def snapshots(prep, previous, queries, positive, release, limit):
    if not queries or queries[0].user is None:
        return {}
    users = {query.user for query in queries}
    cut = queries[0].cutoff
    if cut is None or any(query.cutoff != cut for query in queries):
        raise ValueError("A historical profile batch must share one cutoff.")
    seen = {query.user: set(query.seen) for query in queries}
    data = []
    for window in previous:
        frame = pd.read_parquet(prep / f"{window}.parquet",
                                columns=["user_id", "movie_id", "rating", "timestamp"],
                                filters=[("user_id", "in", list(users)), ("rating", ">=", positive),
                                         ("timestamp", "<", cut)])
        data.append(frame[release[frame.movie_id] <= cut])
    past = (pd.concat(data).sort_values(["timestamp", "movie_id"], kind="stable")
            .groupby("user_id", sort=False).tail(limit))
    result = {}
    for uid, group in past.groupby("user_id", sort=False):
        movies = group.movie_id.to_numpy(dtype=np.int32)
        if not set(movies).issubset(seen[uid]):
            raise ValueError("Profile movies must be present in the original frozen user history.")
        result[int(uid)] = History(movies, group.timestamp.to_numpy(dtype=np.int64),
                                   group.rating.to_numpy(dtype=np.float32))
    return result


def normalize(vector):
    vector = np.asarray(vector, dtype=np.float32)
    norm = np.linalg.norm(vector)
    return vector / norm if norm > 1e-12 else None


def validate_query(query, count):
    if any(movie < 0 or movie >= count for movie in query.anchors) or np.any(query.seen < 0) or np.any(query.seen >= count):
        raise ValueError("Query contains a movie outside the canonical catalogue.")


def index_results(index, vector, mapping, query, release, k, extra=None):
    if vector is None or not k or index.ntotal == 0:
        return EMPTY_RESULT
    depth = min(index.ntotal, max(k * 3, k + len(query.seen) + len(query.anchors)))
    for _ in range(2):
        scores, indexes = index.search(np.ascontiguousarray(vector[None], dtype=np.float32), depth)
        valid = indexes[0] >= 0
        ids = mapping[indexes[0][valid]]
        scores = scores[0][valid]
        valid = eligible(ids, query, release)
        if extra is not None:
            valid &= extra[ids]
        if valid.sum() >= k or depth >= index.ntotal:
            break
        depth = min(index.ntotal, depth * 2)
    ids, scores = ids[valid], scores[valid]
    order = np.lexsort((ids, -scores))[:k]
    return ids[order], scores[order]


class Metadata:
    """Fixed-width hashed metadata and bounded sparse postings in popularity order."""

    def __init__(self, catalogue, popularity, posting_limit):
        self.tokens, self.lengths, self.postings = {}, {}, {}
        self.posting_limit = posting_limit
        self.popularity = popularity
        self.pop_rank = np.empty(len(popularity), dtype=np.int32)
        self.pop_rank[popularity] = np.arange(len(popularity), dtype=np.int32)
        self.countries = catalogue.countries.to_numpy()
        for field, (width, _) in FIELDS.items():
            values = catalogue[field].to_numpy()
            # Full 32-bit token IDs preserve space while avoiding catalogue-wide Python sets.
            dense = np.zeros((len(values), width), dtype=np.uint32)
            for i, items in enumerate(values):
                if field == "original_language":
                    items = (items,) if isinstance(items, str) and items != "und" else ()
                elif not isinstance(items, (tuple, list, np.ndarray)):
                    items = ()
                terms = tuple(dict.fromkeys(str(term).casefold().strip() for term in items if str(term).strip()))
                dense[i, :min(width, len(terms))] = [zlib.crc32(term.encode("utf-8")) or 1 for term in terms[:width]]
            self.tokens[field] = dense
            self.lengths[field] = (dense != 0).sum(axis=1).astype(np.uint8)
            rows, cols = np.nonzero(dense)
            packed = (dense[rows, cols].astype(np.uint64) << np.uint64(32)) | self.pop_rank[rows].astype(np.uint64)
            packed = np.unique(packed)
            bins, starts = np.unique(packed >> np.uint64(32), return_index=True)
            ranks = (packed & np.uint64(2**32 - 1)).astype(np.int32)
            self.postings[field] = (bins, np.r_[starts, len(packed)], ranks)

    def pair(self, field, anchors, ids, vectorized=True):
        values = self.tokens[field]
        lengths = self.lengths[field]
        output = np.full(len(ids), np.nan, np.float32)
        if not anchors:
            return output
        if not vectorized:
            anchor_sets = [set(values[movie]) - {0} for movie in anchors if lengths[movie]]
            for i, movie in enumerate(ids):
                movie_set = set(values[movie]) - {0}
                if movie_set and anchor_sets:
                    output[i] = max(len(movie_set & other) / len(movie_set | other) for other in anchor_sets)
            return output
        candidate = values[ids]
        for anchor in anchors:
            terms = values[anchor, :lengths[anchor]]
            if not len(terms):
                continue
            intersection = np.isin(candidate, terms).sum(axis=1)
            union = lengths[ids] + len(terms) - intersection
            score = np.where(lengths[ids] > 0, intersection / union, np.nan).astype(np.float32)
            output = np.fmax(output, score)
        return output

    def retrieve(self, query, anchors, release, k, fields):
        ids, weights = [], []
        for field in fields:
            bins, starts, ranks = self.postings[field]
            terms = np.unique(self.tokens[field][list(anchors)].ravel())
            terms = terms[terms > 0]
            for term in terms:
                at = np.searchsorted(bins, term)
                if at >= len(bins) or bins[at] != term:
                    continue
                size = starts[at + 1] - starts[at]
                stop = min(starts[at + 1], starts[at] + max(k * 2, self.posting_limit))
                candidates = self.popularity[ranks[starts[at]:stop]]
                valid = eligible(candidates, query, release)
                ids.append(candidates[valid])
                weight = FIELDS[field][1] / np.log2(size + 2)
                weights.append(np.full(valid.sum(), weight, np.float32))
        if not ids:
            return EMPTY_RESULT
        distinct, inverse = np.unique(np.concatenate(ids), return_inverse=True)
        scores = np.bincount(inverse, weights=np.concatenate(weights))
        if len(fields) == 1:
            scores = -self.pop_rank[distinct].astype(np.float64)
        else:
            scores -= self.pop_rank[distinct] * (1e-10 / len(self.pop_rank))
        ordered = top_ids(distinct, scores, k)
        return ordered, scores[np.searchsorted(distinct, ordered)].astype(np.float32)


class FastRetriever:
    def __init__(self, legacy, config):
        self.legacy, self.base = legacy, legacy.baseline
        self.config, self.factors = config, legacy.factors
        self.embeddings, self.release = legacy.content.embeddings, legacy.release
        self.catalogue = self.base.catalogue
        self.ids = np.arange(len(self.release), dtype=np.int32)
        self.metadata = Metadata(self.catalogue, self.factors.popular, config["metadata_postings"])
        vectors = self.factors.items
        bias = self.factors.item_bias
        self.user_index = faiss.IndexFlatIP(vectors.shape[1] + 1)
        self.user_index.add(np.ascontiguousarray(np.column_stack([vectors, bias]), dtype=np.float32))
        self.item_index = faiss.IndexFlatIP(vectors.shape[1])
        self.item_index.add(np.ascontiguousarray(self.factors.unit_items))
        self.gpu_resources = None
        self.accelerator_note = "FAISS CPU"
        selected = config["faiss_device"]
        if selected in {"auto", "gpu"} and hasattr(faiss, "StandardGpuResources") and faiss.get_num_gpus():
            try:
                self.gpu_resources = faiss.StandardGpuResources()
                user = faiss.index_cpu_to_gpu(self.gpu_resources, 0, self.user_index)
                item = faiss.index_cpu_to_gpu(self.gpu_resources, 0, self.item_index)
                self.user_index, self.item_index = user, item
                self.accelerator_note = "FAISS GPU for collaborative flat indexes"
            except RuntimeError as error:
                self.accelerator_note = f"FAISS CPU fallback after GPU initialization error: {error}"
        elif selected == "gpu":
            self.accelerator_note = "FAISS CPU fallback because FAISS CUDA is unavailable"
        self.index = legacy.content.index
        self.index_ids = self.ids
        self.index_kind = "attached"
        self.index_parameters = {}
        self.has_overview = self.catalogue.has_overview.to_numpy()
        self.years = self.catalogue.year.to_numpy(dtype=np.float32, na_value=np.nan)
        self.langs = self.catalogue.original_language.to_numpy()

    def select_index(self, index, ids, kind, parameters):
        if len(ids) != index.ntotal or index.d != self.embeddings.shape[1] or np.any(ids < 0) or np.any(ids >= len(self.ids)):
            raise ValueError("Selected FAISS index rows do not map to the canonical catalogue.")
        self.index, self.index_ids = index, ids
        self.index_kind, self.index_parameters = kind, parameters

    def contexts(self, query, history):
        anchors = tuple(query.anchors)
        if history is None:
            return anchors, self.legacy.content.semantic_profile(query), None, self.factors.item_profile(query)
        ids, timestamps, likes = history.movies, history.timestamps, history.ratings
        days = np.maximum(0, query.cutoff - timestamps) / 86400 if query.cutoff is not None else np.zeros(len(ids))
        weights = ((likes - self.base.config["positive_rating"] + 1)
                   * np.exp2(-days / self.config["profile_half_life_days"])).astype(np.float32)
        profile = normalize(weights @ self.embeddings[ids])
        short = normalize(self.embeddings[ids[-3:]].mean(axis=0))
        rows = self.factors.movie_rows[ids]
        warm = rows >= 0
        collaborative = normalize(weights[warm] @ self.factors.unit_items[rows[warm]]) if warm.any() else None
        return tuple(ids[-3:]), profile, short, collaborative

    def semantic(self, query, vector, k, extra=None):
        index = self.index
        old = getattr(index, "nprobe", None)
        try:
            if "nprobe" in self.index_parameters:
                index.nprobe = self.index_parameters["nprobe"]
            return index_results(index, vector, self.index_ids, query, self.release, k, extra)
        finally:
            if old is not None:
                index.nprobe = old

    def source(self, query, name, k, contexts):
        if k <= 0:
            return EMPTY_RESULT
        anchors, profile, _, recent_cf = contexts
        factors = self.factors
        if name == "popularity":
            ids = factors.popularity(query, k)
            return ids, np.log1p(factors.counts[ids]).astype(np.float32)
        if name == "semantic":
            return self.semantic(query, self.legacy.content.semantic_profile(query), k)
        if name == "profile":
            return self.semantic(query, profile, k) if query.user is not None else EMPTY_RESULT
        if name in {"mf_user", "mf_item", "recent_cf"}:
            index, vector = self.latent_vector(query, name, recent_cf)
            return index_results(index, vector, factors.movie_ids, query, self.release, k)
        if name == "cooccurrence":
            return self.legacy.source(query, name, k)
        fields = {"metadata": tuple(FIELDS), "genre_pop": ("genres",),
                  "language_pop": ("original_language",)}[name]
        return self.metadata.retrieve(query, anchors, self.release, k, fields)

    def lists(self, query, allocation, history):
        validate_query(query, len(self.ids))
        context = self.source_context(query, history, allocation)
        return SourceLists({name: self.source(query, name, k, context) for name, k in allocation.items()})

    def source_context(self, query, history, allocation):
        if "profile" in allocation or "recent_cf" in allocation:
            return self.contexts(query, history)
        return (tuple(history.movies[-3:]) if history is not None else query.anchors, None, None, None)

    def latent_vector(self, query, name, recent_cf):
        factors = self.factors
        if name == "mf_user":
            user = factors.user_rows.get(query.user)
            vector = (np.r_[factors.users[user], np.float32(1)] if user is not None
                      and query.history_size >= self.base.config["min_history"] else None)
            return self.user_index, vector
        return self.item_index, factors.item_profile(query) if name == "mf_item" else recent_cf

    def screening_batch(self, queries, allocation, histories):
        """Batch flat collaborative search while keeping single-request serving timers."""
        contexts = [self.source_context(q, histories.get(q.user), allocation) for q in queries]
        by_query = [{} for _ in queries]
        batch_count = 0
        for name, k in allocation.items():
            if name not in {"mf_user", "mf_item", "recent_cf"}:
                for row, query, context in zip(by_query, queries, contexts, strict=True):
                    row[name] = self.source(query, name, k, context)
                continue
            index = self.user_index if name == "mf_user" else self.item_index
            active = [(i, vector) for i, (query, context) in enumerate(zip(queries, contexts, strict=True))
                      if (vector := self.latent_vector(query, name, context[3])[1]) is not None]
            for row in by_query:
                row[name] = EMPTY_RESULT
            if not active or index.ntotal == 0:
                continue
            batch_count += 1
            depth = min(index.ntotal, max(k * 3, max(k + len(queries[i].seen) + len(queries[i].anchors)
                                                     for i, _ in active)))
            matrix = np.ascontiguousarray([vector for _, vector in active], dtype=np.float32)
            scores, indexes = index.search(matrix, depth)
            for (i, vector), raw_ids, values in zip(active, indexes, scores, strict=True):
                valid = raw_ids >= 0
                ids = self.factors.movie_ids[raw_ids[valid]]
                values = values[valid]
                keep = eligible(ids, queries[i], self.release)
                if keep.sum() < k and depth < index.ntotal:
                    by_query[i][name] = index_results(index, vector, self.factors.movie_ids, queries[i], self.release, k)
                else:
                    ids, values = ids[keep], values[keep]
                    top = np.lexsort((ids, -values))[:k]
                    by_query[i][name] = ids[top], values[top]
        return [SourceLists(row) for row in by_query], batch_count

    def pool(self, query, spec, history=None, lists=None):
        start = time.perf_counter()
        allocation = allocations(spec)
        if lists is None:
            lists = self.lists(query, allocation, history)
        else:
            lists = SourceLists({name: (lists[name][:cap], lists.scores[name][:cap])
                                 for name, cap in allocation.items() if name in lists})
        middle = time.perf_counter()
        ids = fuse06(lists, spec, query)
        # Keep catalogue-only anchors connected across datasets without scanning all vectors.
        if query.user is None and query.anchors and len(ids):
            anchor = query.anchors[0]
            base = self.base
            if base.in_tmdb[anchor] != base.in_movielens[anchor]:
                opposite = base.in_movielens if base.in_tmdb[anchor] else base.in_tmdb
                if not opposite[ids].any():
                    plus = self.semantic(query, self.legacy.content.semantic_profile(query),
                                         min(3, spec["k"]), extra=opposite)[0]
                    if len(plus):
                        ids = np.r_[ids[:spec["k"] - len(plus)], plus]
        return ids, lists, (middle - start) * 1000, (time.perf_counter() - middle) * 1000


def allocations(spec):
    k = spec["k"]
    return {name: max(1, int(np.ceil(k * (1. if name == "popularity" else spec["depth_fraction"]))))
            for name in spec["sources"]}


def fuse06(lists, spec, query):
    k, method = spec["k"], spec["method"]
    active = [(name, ids) for name, ids in lists.items() if len(ids)]
    if not active or k <= 0:
        return EMPTY
    weights = {name: SOURCE_WEIGHT[name] ** spec.get("weight_power", 1.) for name, _ in active}
    if method in {"quota", "adaptive"}:
        if method == "adaptive":
            if query.user is not None:
                focus = ("popularity", "genre_pop", "language_pop") if query.history_size < 5 else (
                    "mf_user", "recent_cf", "profile")
            else:
                focus = ("semantic", "metadata") if "mf_item" not in weights else ("mf_item", "cooccurrence")
            for name in focus:
                if name in weights:
                    weights[name] *= 1.75
        total = sum(weights.values())
        primary = [ids[:max(1, int(k * weights[name] / total))] for name, ids in active]
        ordered = np.concatenate([*primary, *(ids for _, ids in active)])
        _, first = np.unique(ordered, return_index=True)
        return ordered[np.sort(first)[:k]]
    combined, scores = [], []
    for name, ids in active:
        combined.append(ids)
        if method == "weighted":
            raw = lists.scores[name]
            span = raw.max() - raw.min()
            normalized = (0.05 + 0.95 * (raw - raw.min()) / span) if span > 1e-10 else np.ones(len(ids))
            scores.append(weights[name] * normalized)
        elif method in {"rrf", "weighted_rrf"}:
            scores.append((weights[name] if method == "weighted_rrf" else 1.) /
                          (spec["rrf_constant"] + np.arange(1, len(ids) + 1)))
        else:
            raise ValueError(f"Unsupported fusion {method}")
    unique, inverse = np.unique(np.concatenate(combined), return_inverse=True)
    return top_ids(unique, np.bincount(inverse, weights=np.concatenate(scores)), k)


class RequestCache:
    """Per-pipeline bounded LRU. The complete query and history determine cache identity."""

    def __init__(self, limit):
        self.limit = limit
        self.values = OrderedDict()

    def get(self, query, history, request):
        snapshot = () if history is None else (history.movies.tobytes(), history.timestamps.tobytes(),
                                                history.ratings.tobytes())
        key = (query.key, query.user, query.anchors, query.cutoff, query.history_size, query.seen.tobytes(), snapshot)
        if key in self.values:
            self.values.move_to_end(key)
            return self.values[key], True
        result = request()
        if self.limit > 0:
            self.values[key] = result
            if len(self.values) > self.limit:
                self.values.popitem(last=False)
        return result, False
