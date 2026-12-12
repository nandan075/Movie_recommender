"""Historical queries, ranking metrics and comparable evaluation slices."""
from dataclasses import dataclass, field
import time

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.artifacts import read_json


@dataclass
class Query:
    key: int
    anchors: tuple = ()
    user: int | None = None
    seen: np.ndarray = field(default_factory=lambda: np.empty(0, dtype=np.int32))
    relevant: frozenset = frozenset()
    cutoff: int | None = None
    history_size: int = 0


def available(catalogue):
    dates = pd.to_datetime(catalogue["release_date"], errors="coerce")
    year = catalogue["year"].fillna(0).to_numpy(dtype=np.int32)
    fallback = pd.to_datetime(pd.Series(year, index=catalogue.index).astype(str) + "-01-01",
                              format="%Y-%m-%d", errors="coerce")
    dates = dates.fillna(fallback).to_numpy(dtype="datetime64[s]")
    return np.where(np.isnat(dates), -1, dates.astype(np.int64))


def historical_queries(path, previous, target_name, mode, catalogue, config):
    """Use one snapshot per target window and real positive ratings as relevance."""
    if mode not in {"movie", "personal"}:
        raise ValueError(f"Unknown query mode: {mode}")
    windows = read_json(path / "preprocessing_report.json")["windows"]
    cutoff = windows[target_name]["first"]
    target = pd.read_parquet(path / f"{target_name}.parquet",
                             filters=[("rating", ">=", config["positive_rating"])])
    ready = available(catalogue)
    target = target[ready[target.movie_id] <= cutoff]
    rng = np.random.default_rng(config["seed"])
    users = target.user_id.unique()
    if len(users) > config["query_user_limit"]:
        users = rng.choice(users, config["query_user_limit"], replace=False)
    target = target[target.user_id.isin(users)]
    parts = []
    for name in previous:
        if windows[name]["last"] >= cutoff:
            raise ValueError(f"{name} is not strictly earlier than {target_name}.")
        frame = pd.read_parquet(path / f"{name}.parquet", filters=[("user_id", "in", users.tolist())])
        if not frame.empty and frame.timestamp.max() >= cutoff:
            raise ValueError(f"{name} data do not match the recorded temporal boundaries.")
        parts.append(frame)
    history = pd.concat(parts, ignore_index=True) if parts else target.iloc[:0]
    liked = history[(history.rating >= config["positive_rating"]) & (ready[history.movie_id] <= cutoff)]
    liked = liked.sort_values("timestamp", kind="stable").groupby("user_id", sort=False).tail(
        config["history_anchors"])
    anchors = liked.groupby("user_id", sort=False).movie_id.agg(tuple).to_dict()
    if mode == "personal":
        seen = {int(user): group.movie_id.to_numpy(dtype=np.int32)
                for user, group in history.groupby("user_id", sort=False)}
        queries = [Query(int(user), anchors.get(user, ()), int(user), seen.get(user, np.empty(0, np.int32)),
                         frozenset(items), cutoff, len(seen.get(user, ())))
                   for user, items in target.groupby("user_id", sort=True).movie_id]
    else:
        pairs = target[["user_id", "movie_id"]].merge(
            liked[["user_id", "movie_id"]].rename(columns={"movie_id": "anchor"}), on="user_id")
        pairs = pairs[pairs.movie_id.ne(pairs.anchor)]
        queries = [Query(int(anchor), (int(anchor),), relevant=frozenset(items), cutoff=cutoff)
                   for anchor, items in pairs.groupby("anchor", sort=True).movie_id]
    limit = config["query_limit"]
    if len(queries) > limit:
        queries = [queries[index] for index in sorted(rng.choice(len(queries), limit, replace=False))]
    if not queries:
        raise ValueError(f"No labeled {mode} queries in {target_name}. Check source and split size.")
    return queries


def eligible(ids, query, release):
    mask = np.ones(len(ids), dtype=bool)
    if query.cutoff is not None:
        mask &= release[ids] <= query.cutoff
    if query.anchors:
        mask &= ~np.isin(ids, query.anchors)
    if len(query.seen):
        mask &= ~np.isin(ids, query.seen)
    return mask


def top_ids(ids, scores, k):
    ids, scores = np.asarray(ids), np.asarray(scores)
    valid = np.isfinite(scores)
    ids, scores = ids[valid], scores[valid]
    if k <= 0 or not len(ids):
        return np.empty(0, dtype=np.int32)
    if len(ids) > k:
        threshold = np.partition(scores, len(scores) - k)[len(scores) - k]
        above = np.flatnonzero(scores > threshold)
        ties = np.flatnonzero(scores == threshold)
        needed = k - len(above)
        if len(ties) > needed:
            ties = ties[np.argpartition(ids[ties], needed - 1)[:needed]]
        keep = np.r_[above, ties]
        ids, scores = ids[keep], scores[keep]
    return ids[np.lexsort((ids, -scores))].astype(np.int32)


def metrics_at(ranked, relevant, k):
    hits = np.array([movie in relevant for movie in ranked[:k]], dtype=float)
    discounts = 1 / np.log2(np.arange(2, k + 2))
    found = np.flatnonzero(hits)
    return np.array([hits.sum() / k, hits.sum() / len(relevant),
                     (hits @ discounts[:len(hits)]) / discounts[:min(k, len(relevant))].sum(),
                     float(len(found) > 0), 1 / (found[0] + 1) if len(found) else 0])


def report_rankings(queries, ranked, catalogue, config, candidate_sets=None, times=None, cold_items=None,
                    cold_users=None):
    ks = config["ks"]
    if not queries:
        return {"queries": 0}
    india = catalogue["is_indian"].to_numpy()
    genre_sets = {int(movie): {str(word).casefold() for word in catalogue.iloc[movie].genres}
                  for movie in set(int(value) for row in ranked for value in row[:max(ks)])}
    indian_total = int(india.sum())
    seen = set()
    diversity = []
    indian_slots = slots = 0
    sums = {k: np.zeros(5) for k in ks}
    subsets = {"cold_anchor_queries": [], "unknown_user_queries": [], "cold_target_queries": []}
    languages = {}
    recalls = []
    for i, (query, result) in enumerate(zip(queries, ranked, strict=True)):
        for k in ks:
            sums[k] += metrics_at(result, query.relevant, k)
        if candidate_sets is not None:
            recalls.append(len(query.relevant.intersection(candidate_sets[i])) / len(query.relevant))
        chosen = result[:max(ks)]
        seen.update(chosen)
        slots += len(chosen)
        indian_slots += int(india[chosen].sum())
        for movie in chosen:
            language = catalogue.original_language.iat[movie]
            languages[language] = languages.get(language, 0) + 1
        pairs = [(a, b) for j, a in enumerate(chosen) for b in chosen[j + 1:]
                 if genre_sets[a] and genre_sets[b]]
        if pairs:
            diversity.append(float(np.mean([1 - len(genre_sets[a] & genre_sets[b])
                                            / len(genre_sets[a] | genre_sets[b]) for a, b in pairs])))
        if cold_items is not None:
            if query.user is None and query.anchors and cold_items[query.anchors[0]]:
                subsets["cold_anchor_queries"].append(metrics_at(result, query.relevant, max(ks)))
            cold_relevant = [movie for movie in query.relevant if cold_items[movie]]
            if cold_relevant:
                subsets["cold_target_queries"].append(metrics_at(result, cold_relevant, max(ks)))
        if cold_users is not None and query.user is not None and query.user not in cold_users:
            subsets["unknown_user_queries"].append(metrics_at(result, query.relevant, max(ks)))
    names = ("precision", "recall", "ndcg", "hit_rate", "mrr")
    report = {"queries": len(queries), "catalogue_coverage": len(seen) / len(catalogue),
              "diversity_genre_distance": float(np.mean(diversity)) if diversity else None,
              "diversity_queries": len(diversity),
              "indian_catalogue_coverage": int(india[list(seen)].sum()) / indian_total if indian_total else None,
              "indian_recommendation_share": indian_slots / slots if slots else None,
              "recommended_language_slots": languages,
              "top_k": {str(k): dict(zip(names, map(float, value / len(queries)))) for k, value in sums.items()}}
    if recalls:
        report["candidate_recall"] = float(np.mean(recalls))
    if times is not None and len(times):
        report["latency_ms"] = {f"p{p}": float(np.percentile(times, p) * 1000) for p in (50, 95)}
    if cold_items is not None or cold_users is not None:
        report["cold_start_at_max_k"] = {
            label: {"queries": len(values), **(dict(zip(names, map(float, np.mean(values, axis=0))))
                                              if values else {})} for label, values in subsets.items()}
    return report


def timed_rank(queries, ranker, label):
    results, times = [], []
    for query in tqdm(queries, desc=label):
        start = time.perf_counter()
        results.append(ranker(query))
        times.append(time.perf_counter() - start)
    return results, times
