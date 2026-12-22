"""Bounded, temporally eligible candidate retrieval for Notebook 05."""
from dataclasses import replace
import time

import numpy as np
import pandas as pd
from scipy import sparse
from tqdm.auto import tqdm

from src.evaluation.protocol import eligible, top_ids


SOURCES = ("popularity", "sentence_bert", "matrix_factorization", "genre", "metadata",
           "cooccurrence", "user_profile")
FUSIONS = ("union", "weighted", "rrf", "quotas", "adaptive")
WEIGHTS = dict(zip(SOURCES, (0.7, 1.0, 1.1, 0.5, 0.8, 1.3, 1.1)))
EMPTY = np.empty(0, dtype=np.int32)
EMPTY_SCORES = np.empty(0, dtype=np.float32)


class SourceLists(dict):
    """Ranked catalogue IDs with aligned native scores."""

    def __init__(self, results):
        super().__init__((name, result[0]) for name, result in results.items())
        self.scores = {name: result[1] for name, result in results.items()}

    def trimmed(self, k):
        return SourceLists({name: (ids[:k], self.scores[name][:k]) for name, ids in self.items()})


def profile_histories(path, previous, queries, settings, release, count):
    """Read only permitted prior windows. The original query anchors stay frozen."""
    users = [query.user for query in queries]
    cutoff = queries[0].cutoff
    frames = []
    for window in previous:
        frame = pd.read_parquet(path / f"{window}.parquet",
                                columns=["user_id", "movie_id", "rating", "timestamp"],
                                filters=[("user_id", "in", users),
                                         ("rating", ">=", settings["positive_rating"]),
                                         ("timestamp", "<", cutoff)])
        frames.append(frame[release[frame.movie_id] <= cutoff])
    history = pd.concat(frames, ignore_index=True).sort_values("timestamp", kind="stable")
    history = history.groupby("user_id", sort=False).tail(count)
    return {int(uid): (group.movie_id.to_numpy(dtype=np.int32),
                       group.rating.to_numpy(dtype=np.float32) - settings["positive_rating"] + 1)
            for uid, group in history.groupby("user_id", sort=False)}


class Retrieval:
    def __init__(self, baseline, prep, base_end, config):
        self.baseline = baseline
        self.content = baseline.content
        self.factors = baseline.factors
        self.release = self.content.release
        self.config = config
        genres = [tuple(dict.fromkeys(str(value).casefold() for value in row))
                  for row in baseline.columns["genres"]]
        vocabulary = {value: i for i, value in enumerate(sorted({v for row in genres for v in row}))}
        indptr = np.r_[0, np.cumsum([len(row) for row in genres], dtype=np.int32)]
        indices = np.fromiter((vocabulary[value] for row in genres for value in row),
                              dtype=np.int32, count=indptr[-1])
        self.genres = sparse.csr_matrix((np.ones(len(indices), np.float32), indices, indptr),
                                        shape=(len(genres), len(vocabulary)))
        self.genre_postings = self.genres.T.tocsr()
        self.genre_sizes = np.diff(indptr)
        del genres, vocabulary
        # Convert once. Sparse multiplication then visits postings for the query terms.
        self.metadata = self.content.tfidf.T.tocsr()
        # Freeze co-interactions to base_train for every query and experiment.
        history = pd.read_parquet(prep / "base_train.parquet",
                                  columns=["user_id", "movie_id", "timestamp"],
                                  filters=[("rating", ">=", baseline.config["positive_rating"])])
        if (history.timestamp > base_end).any():
            raise ValueError("Co-occurrence inputs extend beyond the frozen base window.")
        if not history.timestamp.is_monotonic_increasing:
            history = history.sort_values("timestamp", kind="stable")
        history = history.groupby("user_id", sort=False).tail(config["cooccurrence_history"])
        _, users = np.unique(history.user_id, return_inverse=True)
        self.by_user = sparse.csr_matrix((np.ones(len(history), np.float32),
                                         (users, history.movie_id.to_numpy(dtype=np.int32))),
                                         shape=(int(users.max()) + 1 if len(users) else 0,
                                                len(self.release)))
        self.by_user.data.fill(1)
        self.by_item = self.by_user.T.tocsr()
        self.degrees = np.diff(self.by_item.indptr)
        self.gpu = None
        if config["use_gpu"]:
            import torch
            if torch.cuda.is_available():
                self.gpu = (torch, torch.as_tensor(self.factors.items, device="cuda"),
                            torch.as_tensor(self.factors.unit_items, device="cuda"))
            else:
                print("CUDA unavailable. Dense MF retrieval uses CPU.")

    def source_names(self, mode):
        return SOURCES if mode == "personal" else SOURCES[:-1]

    def profile(self, query, history):
        if history is None:
            return self.content.semantic_profile(query)
        ids, weights = history
        weights = weights * np.linspace(0.5, 1.0, len(weights), dtype=np.float32)
        vector = weights @ self.content.embeddings[ids]
        return vector / max(np.linalg.norm(vector), 1e-12)

    def semantic(self, query, vector, k):
        if vector is None or not k:
            return EMPTY, EMPTY_SCORES
        length = len(self.release)
        limit = min(length, max(k * 4, k + len(query.seen) + len(query.anchors)))
        for _ in range(2):
            scores, result = self.content.index.search(vector[None, :], limit)
            valid = result[0] >= 0
            ids, values = result[0][valid], scores[0][valid]
            keep = eligible(ids, query, self.release)
            ids, values = ids[keep], values[keep]
            if len(ids) >= k or limit >= length:
                break
            limit = min(length, limit * 2)
        return ids[:k].astype(np.int32, copy=False), values[:k]

    def mf(self, query, k):
        if self.gpu is None:
            minimum = self.baseline.config["min_history"]
            ids = self.factors.candidates(query, k, min_history=minimum)
            sim, rating = self.factors.scores(query, ids, min_history=minimum)
            return ids, np.where(np.isfinite(rating), rating, sim)
        torch, items, unit_items = self.gpu
        factors = self.factors
        row = factors.user_rows.get(query.user) if query.history_size >= self.baseline.config["min_history"] else None
        profile = factors.users[row] if row is not None else factors.item_profile(query)
        if profile is None:
            return EMPTY, EMPTY_SCORES
        scores = ((items if row is not None else unit_items) @
                  torch.as_tensor(profile, device="cuda")).cpu().numpy()
        if row is not None:
            scores += factors.item_bias
        keep = eligible(factors.movie_ids, query, self.release)
        ids = top_ids(factors.movie_ids[keep], scores[keep], k)
        return ids, scores[factors.movie_rows[ids]]

    def cooccurrence(self, query):
        scores = sparse.csr_matrix((1, len(self.release)), dtype=np.float32)
        for anchor in query.anchors:
            if self.degrees[anchor] == 0:
                continue
            row = (self.by_item.getrow(anchor) @ self.by_user).tocsr()
            row.data /= np.sqrt(self.degrees[anchor] * self.degrees[row.indices].astype(np.float32))
            scores = scores.maximum(row)
        return scores

    def genre(self, query):
        scores = sparse.csr_matrix((1, len(self.release)), dtype=np.float32)
        for anchor in query.anchors:
            if self.genre_sizes[anchor] == 0:
                continue
            row = self.genres.getrow(anchor) @ self.genre_postings
            row.data /= self.genre_sizes[anchor] + self.genre_sizes[row.indices] - row.data
            scores = scores.maximum(row)
        return scores

    def source(self, query, name, k, history=None):
        if name == "popularity":
            ids = self.factors.popularity(query, k)
            return ids, np.log1p(self.factors.counts[ids]).astype(np.float32)
        if name == "sentence_bert":
            return self.semantic(query, self.content.semantic_profile(query), k)
        if name == "user_profile":
            return (self.semantic(query, self.profile(query, history), k) if history is not None else
                    (EMPTY, EMPTY_SCORES))
        if name == "matrix_factorization":
            return self.mf(query, k)
        if name == "genre":
            row = self.genre(query)
        elif name == "cooccurrence":
            row = self.cooccurrence(query)
        elif name == "metadata":
            lexical = self.content.lexical_profile(query)
            if lexical is None:
                return EMPTY, EMPTY_SCORES
            row = lexical @ self.metadata
        else:
            raise ValueError(f"Unknown retrieval source {name}")
        valid = eligible(row.indices, query, self.release) & (row.data > 0)
        ids = top_ids(row.indices[valid], row.data[valid], k)
        return ids, row.data[pd.Index(row.indices).get_indexer(ids)]

    def lists(self, query, mode, k, history=None, names=None):
        return SourceLists({name: self.source(query, name, k, history)
                            for name in (self.source_names(mode) if names is None else names)})

    def pool(self, query, lists, method, k):
        return self.cross_source(query, fuse(lists, method, k), k)

    def cross_source(self, query, ids, cap):
        """Provide a bounded content route to the other source for exclusive anchors."""
        if query.user is not None or not query.anchors or cap <= 0:
            return ids
        anchor = query.anchors[0]
        tmdb, ml = self.baseline.in_tmdb, self.baseline.in_movielens
        if tmdb[anchor] == ml[anchor]:
            return ids
        opposite = ml if tmdb[anchor] else tmdb
        if opposite[ids].any():
            return ids
        subset = self.baseline.movielens_ids if tmdb[anchor] else self.baseline.tmdb_ids
        extra = self.content.semantic_subset(query, subset, min(5, cap))
        return np.r_[ids[:cap - len(extra)], extra].astype(np.int32, copy=False)


def fuse(lists, method, k):
    """Combine only observed ranks. None of the sources is a required filter."""
    active = [(name, ids[:k]) for name, ids in lists.items() if len(ids)]
    if not active or k <= 0:
        return EMPTY
    if method in {"union", "quotas", "adaptive"}:
        if method == "union":
            quotas = [k] * len(active)
        elif method == "quotas":
            total = sum(WEIGHTS[name] for name in lists)
            quotas = [max(1, int(k * WEIGHTS[name] / total)) for name, _ in active]
        else:
            # Allocate more slots to available collaborative or content signals.
            weights = [WEIGHTS[name] for name, _ in active]
            quotas = [max(1, round(k * weight / sum(weights))) for weight in weights]
        result = {}
        depth = max(len(ids) for _, ids in active)
        for rank in range(min(depth, max(quotas))):
            for (_, ids), quota in zip(active, quotas, strict=True):
                if rank < min(quota, len(ids)):
                    result[int(ids[rank])] = None
            if len(result) >= k:
                return np.fromiter(result, np.int32, count=len(result))[:k]
        # Backfill quota slack or overlap with the remaining eligible source items.
        for rank in range(depth):
            for _, ids in active:
                if rank < len(ids):
                    result[int(ids[rank])] = None
            if len(result) >= k:
                break
        return np.fromiter(result, np.int32, count=len(result))[:k]
    ids = np.concatenate([ids for _, ids in active])
    scores = []
    for name, ranked in active:
        rank = np.arange(1, len(ranked) + 1, dtype=np.float64)
        if method == "weighted":
            native = lists.scores[name][:len(ranked)].astype(np.float64)
            low, high = native.min(), native.max()
            normalized = 0.1 + 0.9 * (native - low) / (high - low) if high > low else np.ones(len(native))
            scores.append(WEIGHTS[name] * normalized)
        elif method == "rrf":
            scores.append(1 / (60 + rank))
        else:
            raise ValueError(f"Unknown candidate fusion {method}")
    unique, inverse = np.unique(ids, return_inverse=True)
    return top_ids(unique, np.bincount(inverse, weights=np.concatenate(scores)), k)


def list_cache(engine, queries, mode, depth, histories, names=None):
    rows = []
    for query in tqdm(queries, desc=f"{mode} retrieval at depth {depth}"):
        start = time.perf_counter()
        lists = engine.lists(query, mode, depth, histories.get(query.user), names)
        rows.append((lists, (time.perf_counter() - start) * 1000))
    return rows


def functional_queries(catalogue, base_counts):
    """Independent checks for catalogue-only movies and users without labels."""
    from src.evaluation.protocol import Query

    cohorts = {
        "tmdb_only": catalogue.in_tmdb & ~catalogue.in_movielens,
        "movielens_only": catalogue.in_movielens & ~catalogue.in_tmdb,
        "without_base_interactions": base_counts == 0,
    }
    samples = {}
    for label, mask in cohorts.items():
        ids = np.flatnonzero(mask)
        positions = np.linspace(0, len(ids) - 1, min(12, len(ids)), dtype=np.int32)
        samples[label] = [Query(int(ids[pos]), (int(ids[pos]),)) for pos in positions]
    samples["new_user_no_history"] = [Query(-1, user=-1)]
    anchors = samples["without_base_interactions"][:4] or [Query(0, (0,))]
    samples["new_user_seeded"] = [replace(query, user=-1, history_size=1) for query in anchors]
    return samples
