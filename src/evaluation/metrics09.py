"""Paired evaluation on the unchanged Notebook 08 query snapshots."""

from itertools import combinations
from time import perf_counter

import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.evaluation.ann06 import percentiles
from src.evaluation.protocol import eligible, metrics_at
from src.inference.cold09 import run_policy

RATES = {
    "cold_candidate_recall": ("pool_cold_hits", "cold_targets"),
    "cold_shortlist_recall": ("short_cold_hits", "cold_targets"),
    "cold_top10_recall": ("top10_cold_hits", "cold_targets"),
    "survival": ("short_hits", "pool_hits"),
    "cold_survival": ("short_cold_hits", "pool_cold_hits"),
}
MEANS = (
    "ndcg5",
    "ndcg10",
    "ndcg20",
    "recall5",
    "recall10",
    "recall20",
    "precision10",
    "hit10",
    "mrr10",
    "candidate_recall",
    "shortlist_recall",
    "diversity",
    "popularity",
    "popularity_lift",
    "warm_ndcg10",
    "cold_ndcg10",
)
TIMES = ("retrieval_ms", "shortlist_ms", "ranking_ms", "latency_ms")
STAGES = ("raw", "reserve", "pool", "short", "top10")


def groups(e, q):
    if q.user is not None:
        return (
            ["no_history"]
            if not q.history_size
            else ["returning", "sparse_history" if q.history_size < 3 else "established"]
        )
    i = q.anchors[0]
    b = e.base
    return ["cold" if e.cold[i] else "warm"] + [
        k
        for k, v in {
            "tmdb_only": b.in_tmdb[i] and not b.in_movielens[i],
            "ml_only": b.in_movielens[i] and not b.in_tmdb[i],
            "indian": b.catalogue.is_indian.iat[i],
            "incomplete": not b.has_overview[i],
        }.items()
        if v
    ]


def profile(matrix, cols, mask):
    x = matrix[mask]
    result = {}
    for j, col in enumerate(cols):
        valid = x[:, j][np.isfinite(x[:, j])]
        result[col + "_missing"] = int(len(x) - len(valid))
        result[col + "_mean"] = float(valid.mean()) if len(valid) else None
    return result


def record(e, q, r, trace, ms, key, features):
    target = np.array(sorted(q.relevant), dtype=np.int32)
    if (
        not len(target)
        or not eligible(target, q, e.engine.release).all()
        or not e.base.in_movielens[target].all()
    ):
        raise ValueError(f"Invalid relevance or eligibility for {key}")
    if (
        not eligible(r.pool, q, e.engine.release).all()
        or not np.isin(r.shortlist, r.pool).all()
        or not np.isin(r.ids, r.shortlist).all()
        or not np.isfinite(r.scores).all()
    ):
        raise ValueError(f"Invalid recommendations for {key}")
    top = r.ids
    ranked = e.base.sort(r.shortlist, r.final_scores, 20)
    if not np.array_equal(top, ranked[:10]):
        raise ValueError("Inconsistent ranking prefixes")
    cold = target[e.cold[target]]
    warm = target[~e.cold[target]]
    info = {
        **key,
        "groups": groups(e, q),
        "recommended": ranked.tolist(),
        "targets": len(target),
        "cold_targets": len(cold),
        "latency_ms": ms,
        "strategy": r.strategy,
        **{name: trace[name] for name in TIMES[:-1]},
    }
    for name, ids in zip(
        STAGES,
        [trace["raw"], trace.get("extra", np.array([], dtype=int)), r.pool, r.shortlist, top],
        strict=True,
    ):
        if len(np.unique(ids)) != len(ids):
            raise ValueError("Duplicate candidate")
        info.update(
            {
                name + "_size": len(ids),
                name + "_hits": int(np.isin(target, ids).sum()),
                name + "_cold": int(e.cold[ids].sum()),
                name + "_cold_hits": int(np.isin(cold, ids).sum()),
            }
        )
    for k in (5, 10, 20):
        prec, rec, ndcg, hit, mrr = metrics_at(ranked, q.relevant, k)
        info[f"recall{k}"], info[f"ndcg{k}"] = float(rec), float(ndcg)
        if k == 10:
            info.update(precision10=float(prec), hit10=float(hit), mrr10=float(mrr))
    genre = [e.base.normalized(int(i))["genres"] for i in top]
    distances = [1 - len(a & b) / len(a | b) for a, b in combinations(genre, 2) if a and b]
    pop = e.features.legacy.pop
    info.update(
        relevant_cold_ids=[],
        relevant_cold_ranks=[],
        candidate_recall=info["pool_hits"] / len(target),
        shortlist_recall=info["short_hits"] / len(target),
        diversity=float(np.mean(distances)) if distances else None,
        popularity=float(pop[top].mean()) if len(top) else None,
        popularity_lift=float(pop[top].mean() - pop[target].mean()) if len(top) else None,
        warm_ndcg10=float(metrics_at(top, set(warm), 10)[2]) if len(warm) else None,
        cold_ndcg10=float(metrics_at(top, set(cold), 10)[2]) if len(cold) else None,
        missed_cold=cold[~np.isin(cold, top)][:3].tolist(),
        relevant_top10=[int(i) for i in top if i in q.relevant],
    )
    if "features" in trace:
        # Keep rank positions of the actual labeled failures. Item coverage alone
        # cannot explain why a personalized candidate disappears below rank ten.
        relevant_cold = np.isin(r.shortlist, cold)
        if relevant_cold.any():
            ordered = e.base.sort(r.shortlist, r.final_scores, len(r.shortlist))
            info["relevant_cold_ids"] = r.shortlist[relevant_cold].tolist()
            info["relevant_cold_ranks"] = [
                int(np.flatnonzero(ordered == i)[0]) + 1 for i in info["relevant_cold_ids"]
            ]
        for is_cold in (False, True):
            mask = e.cold[r.shortlist] == is_cold
            first = e.cold[r.pool] == is_cold

            def mean(x):
                y = x[np.isfinite(x)]
                return float(y.mean()) if len(y) else None

            features.append(
                {
                    **key,
                    "slice": "all",
                    "cold": is_cold,
                    "rows": int(mask.sum()),
                    "first_mean": mean(r.stage_scores[first])
                    if r.stage_scores is not None
                    else None,
                    "model_mean": mean(trace["original"][mask]),
                    "final_mean": mean(r.final_scores[mask]),
                    **(profile(trace["features"], trace["columns"], mask) if mask.any() else {}),
                }
            )
        if relevant_cold.any():
            features.append(
                {
                    **key,
                    "cold": True,
                    "slice": "relevant",
                    "rows": int(relevant_cold.sum()),
                    "model_mean": mean(trace["original"][relevant_cold]),
                    "final_mean": mean(r.final_scores[relevant_cold]),
                    **profile(trace["features"], trace["columns"], relevant_cold),
                }
            )
    return info


def evaluate(e, qs, mode, split, policies, model, features):
    rows = {p.name: [] for p in policies}
    for i, q in enumerate(tqdm(qs, desc=f"{mode} {split} x {len(policies)}")):
        at = i % len(policies)
        for p in policies[at:] + policies[:at]:
            start = perf_counter()
            r, trace = run_policy(e, q, p, model)
            e._response(r)
            ms = (perf_counter() - start) * 1000
            key = dict(query_key=int(q.key), mode=mode, split=split, policy=p.name)
            rows[p.name].append(record(e, q, r, trace, ms, key, features))
    return {n: pd.DataFrame(v) for n, v in rows.items()}


def ratio(a, b):
    return float(a / b) if b else None


def summary(frame, e, subgroups=True):
    if frame.empty:
        return {"queries": 0}
    out = {"queries": len(frame)}
    for k in MEANS:
        valid = frame[k].dropna()
        out[k] = float(valid.mean()) if len(valid) else None
    for k in (
        "targets",
        "cold_targets",
        *(s + "_" + t for s in STAGES for t in ("size", "hits", "cold", "cold_hits")),
    ):
        out[k] = int(frame[k].sum())
    for k, (a, b) in RATES.items():
        out[k] = ratio(out[a], out[b])
    for k in TIMES:
        out[k] = percentiles(frame[k])
    ids = np.unique([i for row in frame.recommended for i in row[:10]]).astype(int)
    out["coverage"] = dict(
        catalogue=ratio(len(ids), len(e.cold)),
        cold=ratio(e.cold[ids].sum(), e.cold.sum()),
        warm=ratio((~e.cold[ids]).sum(), (~e.cold).sum()),
    )
    if subgroups:
        labels = (
            ("warm", "cold", "tmdb_only", "ml_only", "indian", "incomplete")
            if frame["mode"].iat[0] == "movie"
            else ("no_history", "returning", "sparse_history", "established")
        )
        out["groups"] = {
            g: summary(frame[frame.groups.map(lambda gs, group=g: group in gs)], e, False)
            for g in labels
        }
    return out


def paired(frame, ref, cfg):
    if not np.array_equal(frame.query_key, ref.query_key):
        raise ValueError("Unpaired query rows")
    rng = np.random.default_rng(cfg["seed"])

    def stats(f):
        return f[
            [
                "ndcg10",
                "candidate_recall",
                "shortlist_recall",
                "short_cold_hits",
                "top10_cold_hits",
                "cold_targets",
            ]
        ].to_numpy(float)

    a, b = stats(frame), stats(ref)

    def delta(x, y):
        v = (x - y) / len(a)
        return [*v[:3], ratio(x[3] - y[3], x[5]), ratio(x[4] - y[4], x[5])]

    direct = delta(a.sum(0), b.sum(0))
    draws = []
    for _ in range(cfg["bootstrap_draws"]):
        idx = rng.integers(len(a), size=len(a))
        draws.append(delta(a[idx].sum(0), b[idx].sum(0)))
    result = {}
    for k, d, vs in zip(
        (
            "ndcg10",
            "candidate_recall",
            "shortlist_recall",
            "cold_shortlist_recall",
            "cold_top10_recall",
        ),
        direct,
        zip(*draws, strict=True),
        strict=True,
    ):
        good = [float(x) for x in vs if x is not None]
        result[k] = {
            "delta": None if d is None else float(d),
            "ci95": np.percentile(good, [2.5, 97.5]).tolist() if good else None,
            "valid_draws": len(good),
        }
    return result


def replay(frame, path, mode, split, smoke):
    saved = pd.read_parquet(
        path / f"{mode}_{split}.parquet",
        columns=[
            "policy",
            "query_key",
            "recommended",
            "ndcg10",
            "candidate_recall",
            "cold_targets",
        ],
    )
    name = "rollback" if mode == "movie" else "sparse_0"
    if smoke and name not in set(saved.policy) and mode == "personal":
        name = "nb4"
    ref = saved[saved.policy == name].set_index("query_key")
    fresh = frame.set_index("query_key")
    if not ref.index.is_unique or not fresh.index.is_unique:
        raise ValueError("Duplicate query keys in baseline comparison")
    if not fresh.index.isin(ref.index).all() or (not smoke and len(ref) != len(fresh)):
        raise ValueError(f"{mode} {split} query cohort differs from 08")
    ref = ref.loc[fresh.index]
    same = sum(
        np.array_equal(a[:10], b) for a, b in zip(fresh.recommended, ref.recommended, strict=True)
    )
    result = dict(
        queries=len(fresh),
        identical_top10=same,
        reference=name,
        **{
            "max_error_" + k: float((fresh[k] - ref[k]).abs().max())
            for k in ("ndcg10", "candidate_recall", "cold_targets")
        },
    )
    print(mode, split, "replay", result, flush=True)
    if same != len(fresh) or any(v > 1e-10 for k, v in result.items() if k.startswith("max_error")):
        raise ValueError(f"Frozen 08 regression. Stop comparison. {result}")
    return result
