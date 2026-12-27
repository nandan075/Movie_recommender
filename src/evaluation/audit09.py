"""Input alignment, functional probes and temporally isolated challenger fitting."""

from dataclasses import replace

import lightgbm as lgb
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from tqdm.auto import tqdm

from src.artifacts import SPLITS, read_json
from src.evaluation.benchmark06 import stratified
from src.evaluation.protocol import Query, eligible, historical_queries
from src.inference.cold09 import FIELDS, retrieve, run_policy, signals


def archived_diagnosis(ref):
    """Disentangle the shared fallback from the size of the retrieval reserve."""
    fields = [
        "query_key",
        "policy",
        "strategy",
        "ndcg10",
        "cold_retrieved",
        "cold_shortlist",
        "cold_hits",
    ]
    movie = pd.read_parquet(ref / "movie_validation.parquet", columns=fields)
    ref_scores = movie[movie.policy == "rollback"].set_index("query_key").ndcg10
    rows = []
    for (name, route), part in movie.groupby(["policy", "strategy"]):
        rows.append(
            dict(
                policy=name,
                route=route,
                queries=len(part),
                ndcg10=float(part.ndcg10.mean()),
                matched_control=float(ref_scores.loc[part.query_key].mean()),
                **{k: int(part[k].sum()) for k in fields[-3:]},
            )
        )
    return rows


def audit(e, prep):
    b = e.base
    n = len(e.cold)
    cat = b.catalogue
    if not np.array_equal(cat.movie_id, np.arange(n)) or not cat.key.is_unique:
        raise ValueError("Ambiguous canonical key or movie_id")
    ml = pd.read_parquet(prep / "movielens_id_map.parquet")
    tm = pd.read_parquet(prep / "tmdb_id_map.parquet")

    def ids(frame):
        v = frame.movie_id.to_numpy(dtype=np.int64)
        if np.any((v < 0) | (v >= n)):
            raise ValueError("Out-of-catalogue IDs")
        return v

    if (
        not ml.movieId.is_unique
        or not np.array_equal(np.unique(ids(ml)), np.flatnonzero(b.in_movielens))
        or not np.array_equal(ids(tm), np.flatnonzero(cat.tmdb_id.notna()))
        or not np.array_equal(tm.tmdb_id.to_numpy(), cat.tmdb_id.iloc[ids(tm)].to_numpy())
        or not tm.loc[tm.in_tmdb, "tmdb_id"].is_unique
    ):
        raise ValueError("Source map conflicts with canonical movie IDs")
    index = e.engine
    if index.index.ntotal != n or not np.array_equal(np.sort(index.index_ids), np.arange(n)):
        raise ValueError("Selected FAISS rows do not cover the catalogue exactly once")
    windows = read_json(prep / "preprocessing_report.json")["windows"]
    end = -1
    counts = np.zeros(n, np.int64)
    # Only audit actual train/dev and validation rows here. Test rows stay sealed.
    for k in SPLITS:
        w = windows[k]
        if not end < w["first"] <= w["last"]:
            raise ValueError("Overlapping time windows")
        end = w["last"]
        if k == "test":
            continue
        check_window(prep, k, w, e, counts if k == "base_train" else None)
    if not np.array_equal(counts, e.factors.counts):
        raise ValueError("Base-training interaction counts disagree with factors")
    return dict(
        catalogue=n,
        canonical_keys=n,
        ml_links=len(ml),
        tmdb_links=len(tm),
        ml_aliases=int(len(ml) - ml.movie_id.nunique()),
        tmdb_only=int((b.in_tmdb & ~b.in_movielens).sum()),
        unknown_release=int((index.release == -1).sum()),
        faiss_rows=int(index.index.ntotal),
        cold_items=int(e.cold.sum()),
        cold_factors_missing=int((e.cold & (e.factors.movie_rows < 0)).sum()),
        sparse_items=int(((counts > 0) & (counts < 5)).sum()),
        windows=windows,
    )


def check_window(prep, k, w, e, counts=None):
    for batch in pq.ParquetFile(prep / f"{k}.parquet").iter_batches(
        batch_size=131072, columns=["movie_id", "timestamp", "rating"]
    ):
        movie, ts, rating = (c.to_numpy() for c in batch.columns)
        if (
            not np.all((movie >= 0) & (movie < len(e.cold)))
            or not e.base.in_movielens[movie].all()
            or not np.all((ts >= w["first"]) & (ts <= w["last"]))
            or not np.all((rating >= 0.5) & (rating <= 5))
        ):
            raise ValueError(f"Invalid timestamps, movie IDs or labels in {k}")
        if counts is not None:
            np.add.at(counts, movie, 1)


def simulate(x, meta):
    copy = x.copy()
    for key in ("cf", "rating"):
        copy[:, FIELDS.index(key)] = np.nan
    for key in ("has_factor", "popularity", "sparse"):
        copy[:, FIELDS.index(key)] = 0
    for key in ("missing_cf", "missing_rating", "cold"):
        copy[:, FIELDS.index(key)] = 1
    copy[:, FIELDS.index("calibrated")] = meta
    return copy


def train(e, prep, mode, cfg, probe):
    diagnosis = dict(
        cold_shortlist_hits=probe["short_cold_hits"],
        cold_top10_hits=probe["top10_cold_hits"],
        cold_slots=probe["short_cold"],
    )
    if probe["short_cold_hits"] and probe["top10_cold_hits"] == probe["short_cold_hits"]:
        return None, dict(
            **diagnosis, reason="All shortlisted relevant cold items already reach top 10"
        )
    # No use of old ranker output as a feature on its own training window.
    qs = historical_queries(prep, SPLITS[:2], "rank_train", mode, e.base.catalogue, e.base.config)
    qs = stratified(qs, cfg["train_queries"], cfg["seed"])
    rng = np.random.default_rng(cfg["seed"])
    matrices, labels = [], []
    for q in tqdm(qs, desc=mode + " train only on rank_train"):
        if not q.anchors:
            continue
        _, ids, _, extra = retrieve(e, q, 50)
        if not eligible(ids, q, e.engine.release).all():
            raise ValueError("Ineligible training candidate")
        y = np.isin(ids, list(q.relevant))
        if not y.any() or y.all():
            continue
        neg = np.flatnonzero(~y)
        keep = np.sort(np.r_[np.flatnonzero(y), rng.choice(neg, min(len(neg), 100), replace=False)])
        x, meta = signals(e, q, ids[keep], np.isin(ids[keep], extra), keep / len(ids))
        mask = (~e.cold[ids[keep]]) & (rng.random(len(keep)) < 0.25)
        matrices.extend([x, simulate(x[mask], meta[mask])])
        labels.extend([y[keep], y[keep][mask]])
    if not labels:
        return None, dict(**diagnosis, reason="No mixed train groups")
    X, Y = np.vstack(matrices), np.concatenate(labels).astype(int)
    options = dict(
        objective="binary",
        learning_rate=0.07,
        num_leaves=12,
        min_data_in_leaf=5 if cfg["smoke"] else 40,
        deterministic=True,
        force_col_wise=True,
        num_threads=1,
        seed=cfg["seed"],
        verbosity=-1,
    )
    model = lgb.train(
        options, lgb.Dataset(X, label=Y, feature_name=list(FIELDS)), num_boost_round=cfg["rounds"]
    )
    return model, dict(
        **diagnosis,
        rows=len(Y),
        positives=int(Y.sum()),
        groups=len(labels) // 2,
        parameters=options,
        features=list(FIELDS),
        bytes=len(model.model_to_string().encode()),
    )


def functional(e, p, mode, model, cfg):
    b = e.base
    if mode == "personal":
        anchors = e.factors.popular[:3]
        samples = {
            "new": [Query(-1, user=-1)],
            "sparse": [Query(-1, (int(anchors[0]),), -1, anchors[:1], history_size=1)],
            "returning": [Query(-1, tuple(anchors), -1, anchors, history_size=3)],
        }
    else:
        samples = {}
        for k, mask in dict(
            indian=b.catalogue.is_indian.to_numpy(),
            tmdb_only=b.in_tmdb & ~b.in_movielens,
            ml_only=b.in_movielens & ~b.in_tmdb,
            incomplete=~b.has_overview,
            cold=e.cold,
            warm=~e.cold,
        ).items():
            ids = np.flatnonzero(mask)
            samples[k] = [
                Query(int(i), (int(i),))
                for i in ids[
                    np.linspace(
                        0, len(ids) - 1, min(len(ids), cfg["functional_queries"]), dtype=int
                    )
                ]
            ]
    report = {}
    for label, qs in samples.items():
        report[label] = []
        for q in qs:
            r, _ = run_policy(e, q, p, model)
            again, _ = run_policy(e, replace(q, relevant=frozenset({0})), p, model)
            valid = bool(
                0 < len(r.ids) == len(set(r.ids))
                and eligible(r.ids, q, e.engine.release).all()
                and np.array_equal(r.ids, again.ids)
                and np.isfinite(r.scores).all()
            )
            opposite = b.in_movielens if label == "tmdb_only" else b.in_tmdb
            report[label].append(
                dict(valid=valid, ids=r.ids.tolist(), cross=bool(opposite[r.pool].any()))
            )
    ok = all(row["valid"] for rows in report.values() for row in rows)
    for name in ("tmdb_only", "ml_only"):
        if report.get(name):
            ok &= any(r["cross"] for r in report[name])
    return dict(valid=ok, probes=report)
