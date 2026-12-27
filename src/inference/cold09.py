"""Opt-in policies for an already verified Notebook 08 engine. No label access."""

import warnings
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

import lightgbm as lgb
import numpy as np

from src.artifacts import read_json, sha256
from src.evaluation.protocol import eligible
from src.inference.artifacts import source_digest, validated_stage
from src.inference.engine import RecommendationEngine, position
from src.ranking.features07 import NAMES
from src.ranking.hybrid import FEATURES
from src.ranking.optimized_retrieval import SourceLists
from src.ranking.retrieval06 import validate_query
from src.ranking.training07 import predict

STAGE = "09_cold_start_optimization"
BASE = "baseline08"


@dataclass(frozen=True)
class Policy:
    name: str = BASE
    method: str = "original"
    size: int = 500
    quota: int = 0
    scoring: str = "original"
    reserve: int = 0
    probes: int = 0


def experiments(mode):
    control = Policy()
    standard = Policy("protected", "protected", 500, 25, "original", 50)
    if mode == "movie":
        choices = [
            control,
            Policy("retrieval_only", "original", 500, 0, "original", 50),
            standard,
            Policy("quota10", "protected", 500, 10, "original", 50),
            Policy("short300", "protected", 300, 25, "original", 50),
            Policy("short700", "protected", 700, 25, "original", 50),
            *[
                Policy(n, n, 500, 25, "original", 50)
                for n in ("separate", "rank", "normalized", "adaptive")
            ],
        ]
        method = "protected"
    else:
        choices = [control, Policy("expanded", "all", 0, 0, "original", 50)]
        method = "all"
    size, quota = (500, 25) if mode == "movie" else (0, 0)
    choices += [
        Policy(n, method, size, quota, n, 50)
        for n in (
            "semantic",
            "metadata",
            "calibrated",
            "confidence",
            "soft",
            "query",
            "conservative",
            "learned",
        )
    ]
    # Bound IVF cost independently of the 08 settings. Probe count is an ablation,
    # never a change to the baseline or to the stored index.
    return choices + [
        Policy("fast_" + style, method, 300 if size else 0, quota, style, 50, 8)
        for style in ("original", "calibrated", "learned")
    ]


def normalize(values):
    x = np.asarray(values, dtype=float)
    mask = np.isfinite(x)
    y = np.full(len(x), np.nan)
    if mask.any():
        span = np.ptp(x[mask])
        y[mask] = (x[mask] - x[mask].min()) / span if span else 0.5
    return y


def blend(columns, weights):
    x = np.column_stack(columns)
    w = np.broadcast_to(np.column_stack([np.broadcast_to(v, len(x)) for v in weights]), x.shape)
    valid = np.isfinite(x)
    total = (valid * w).sum(axis=1)
    return np.divide(
        (np.where(valid, x, 0) * w).sum(axis=1), total, out=np.full(len(x), np.nan), where=total > 0
    )


def union(ids, extra):
    joined = np.concatenate((ids, extra)).astype(np.int32)
    return joined[np.sort(np.unique(joined, return_index=True)[1])]


def shortlist(ids, stage, sem, cold, policy, sort, weak):
    size = min(policy.size, len(ids))
    c = cold[ids]
    if policy.method == "original":
        return sort(ids, stage, size)
    if policy.method in ("rank", "normalized"):
        if policy.method == "rank":

            def rrf(x):
                ordered = sort(ids, x, len(ids))
                return 1 / (61 + position(ordered, ids))

            fusion = 0.55 * rrf(stage) + 0.45 * rrf(sem)
        else:
            fusion = blend([normalize(stage), normalize(sem)], [0.55, 0.45])
        return sort(ids, fusion, size)
    quota = policy.quota
    if policy.method == "adaptive":
        quota = quota * 2 if weak else max(1, quota // 2)
    # Quotas affect eligibility for scoring only. No slot is reserved in the answer.
    protect = sort(ids[c], sem[c], min(quota, size))
    if policy.method == "separate":
        warm = sort(ids[~c], stage[~c], size - len(protect))
        return union(union(warm, protect), sort(ids[c], sem[c], size))[:size]
    return union(protect, sort(ids, stage, size))[:size]


FIELDS = (
    "semantic",
    "genre",
    "keywords",
    "overview",
    "same_language",
    "year",
    "cf",
    "rating",
    "popularity",
    "cold",
    "sparse",
    "missing_cf",
    "missing_rating",
    "retrieval_rank",
    "new_source",
    "metadata_missing",
    "calibrated",
    "has_factor",
    "history",
)


def signals(e, q, ids, source, rank):
    base = e.base
    if q.user is not None:
        # The personal candidate union is sorted by canonical ID, not relevance.
        rank = np.full(len(ids), np.nan)
    profile = e.content.semantic_profile(q)
    sem = (
        (e.engine.embeddings[ids] @ profile + 1) / 2
        if profile is not None
        else np.full(len(ids), np.nan)
    )
    pairs = e.features.legacy.pairs(q.anchors, ids)
    words = e.features.words
    anchors = [words(a) for a in q.anchors if words(a)]
    overview = np.full(len(ids), np.nan)
    if anchors:
        for i, item in enumerate(ids):
            tokens = words(int(item))
            if tokens:
                overview[i] = max(len(tokens & a) / np.sqrt(len(tokens) * len(a)) for a in anchors)
    cf, rating = e.factors.scores(q, ids, min_history=base.config["min_history"])
    counts = e.factors.counts[ids]
    pop = np.log1p(counts) / max(1.0, float(e.features.legacy.pop[e.factors.popular[0]]))
    genre, keywords, lang = [pairs[k] for k in ("genre", "keywords", "same_language")]
    year = np.exp(-pairs["year_gap"] / 12)
    meta = blend([sem, genre, keywords, overview, lang, year], [0.52, 0.15, 0.12, 0.1, 0.06, 0.05])
    sparse = (counts > 0) & (counts < 5)
    support = np.where(sparse, 0.15, 0.55)
    prior = np.where(counts > 0, pop, np.nan)
    calibrated = blend(
        [meta, (cf + 1) / 2, np.clip((rating - 0.5) / 4.5, 0, 1), prior],
        [1, support, support, 0.06],
    )
    x = np.column_stack(
        (
            sem,
            genre,
            keywords,
            overview,
            lang,
            year,
            cf,
            rating,
            pop,
            counts == 0,
            sparse,
            ~np.isfinite(cf),
            ~np.isfinite(rating),
            rank,
            source,
            ~base.has_overview[ids],
            calibrated,
            e.factors.movie_rows[ids] >= 0,
            np.full(len(ids), np.log1p(q.history_size)),
        )
    ).astype(np.float32)
    return x, meta


def rescore(e, q, ids, original, policy, x, meta, weak, model):
    style = policy.scoring
    baseline = normalize(original)
    if style == "learned":
        return blend([baseline, normalize(model.predict(x, num_threads=1))], [0.4, 0.6])
    sim = x[:, 0]
    if style in ("semantic", "metadata"):
        return blend([baseline, sim if style == "semantic" else meta], [0.7, 0.3])
    # A cold item has no reliable collaborative estimate. Use available signals
    # instead of injecting a zero rating. Warm items keep the hybrid model.
    cal = x[:, FIELDS.index("calibrated")]
    reliability = np.where(e.cold[ids], 0.0, np.where(e.factors.counts[ids] < 5, 0.7, 1.0))
    if style == "soft":
        reliability = np.full(len(ids), 0.72)
    if style == "query":
        reliability *= 0.6 if weak else 0.93
    if style == "confidence":
        ordered = np.sort(original)
        strong = len(ids) > 10 and ordered[-1] - ordered[-11] > 0.25 * np.ptp(ordered)
        if strong:
            return original
        reliability *= 0.8
    if style == "conservative":
        if not weak or not any(e.base.has_overview[a] for a in q.anchors):
            return original
        reliability = np.where(e.base.has_overview[ids], 0.85, 1.0)
    combined = blend([baseline, cal], [reliability, 1 - reliability])
    return np.where(np.isfinite(combined), combined, baseline)


def retrieve(e, q, reserve, probes=0):
    if q.user is None:
        ids, lists, _, _ = e.engine.pool(q, e.config["retrieval"])
    else:
        ids, lists = e.base.candidates(q), None
    raw = ids
    extra = np.empty(0, np.int32)
    if reserve and q.anchors:
        with e.lock:
            params = e.engine.index_parameters
            try:
                if probes and "nprobe" in params:
                    e.engine.index_parameters = {**params, "nprobe": min(probes, params["nprobe"])}
                extra, scores = e._semantic(q, reserve, cold_only=True)
            finally:
                e.engine.index_parameters = params
        ids = union(ids, extra)
        if lists is not None:
            sources = {k: (v, lists.scores[k]) for k, v in lists.items()}
            old, values = sources.get("semantic", (extra, scores))
            take = ~np.isin(extra, old)
            sources["semantic"] = (np.r_[old, extra[take]], np.r_[values, scores[take]])
            lists = SourceLists(sources)
    return raw, ids, lists, extra


def run_policy(e, q, p, model=None, limit=10):
    start = perf_counter()
    validate_query(q, len(e.cold))
    personal = q.user is not None
    no_history = (
        personal
        and not q.anchors
        and not (q.user in e.factors.user_rows and q.history_size >= e.base.config["min_history"])
    )
    if no_history:
        out = RecommendationEngine.personal(e, q, 0, limit)
        return out, dict(
            raw=out.pool,
            retrieval_ms=(perf_counter() - start) * 1000,
            shortlist_ms=0.0,
            ranking_ms=0.0,
        )
    raw, ids, lists, extra = retrieve(e, q, p.reserve, p.probes)
    t1 = perf_counter()
    if not len(ids):
        raise ValueError("No eligible candidates")
    weak = not q.anchors or all(
        e.factors.movie_rows[a] < 0 or e.factors.counts[a] < 5 for a in q.anchors
    )
    stage = None
    if personal:
        short = ids
    else:
        light = e.features.light(q, ids, lists, None)
        stage = predict(e.first, light)
        short = (
            e.base.sort(ids, stage, e.config["shortlist"])
            if p.name == BASE
            else shortlist(ids, stage, light[:, 0], e.cold, p, e.base.sort, weak)
        )
    t2 = perf_counter()
    if personal:
        frame = e.base.features(q, short)
        scores = e.base.model_scores(e.personal_model, q, short, frame)
        matrix = frame.to_numpy()
    else:
        matrix = e.features.rich(q, short, light[position(ids, short)], None)
        scores = predict(e.movie_model, matrix)
    original = scores
    if p.scoring != "original":
        x, meta = signals(e, q, short, np.isin(short, extra), position(ids, short) / len(ids))
        scores = rescore(e, q, short, scores, p, x, meta, weak, model)
    out = e._rank(q, ids, short, scores, p.name, limit, stage, len(extra))
    return out, dict(
        raw=raw,
        extra=extra,
        features=matrix,
        columns=FEATURES if personal else NAMES,
        original=original,
        retrieval_ms=(t1 - start) * 1000,
        shortlist_ms=(t2 - t1) * 1000,
        ranking_ms=(perf_counter() - t2) * 1000,
    )


class ReviewedEngine(RecommendationEngine):
    """Optional adapter. Loading an ordinary 08 bundle uses only its original policies."""

    def enable_reviewed(self, folder, approved_manifest_sha256):
        folder = Path(folder)
        if sha256(folder / "manifest.json") != approved_manifest_sha256:
            raise ValueError("Review digest mismatch")
        info = validated_stage(folder, STAGE)
        if (
            info["smoke"]
            or self.config["smoke"]
            or info["baseline_version"] != self.config["version"]
        ):
            raise ValueError("Full matching validation required")
        if source_digest(Path(__file__).read_text(encoding="utf8")) != info["sources"][__name__]:
            raise ValueError("Policy implementation changed after evaluation")
        decision = read_json(folder / "selected_policy.json")
        verdict = read_json(folder / "heldout_evaluation.json")
        files = {item["filename"] for item in info["artifacts"]}
        if (
            not {"selected_policy.json", "heldout_evaluation.json"} <= files
            or decision != info["selection"]
            or set(decision) != {"movie", "personal"}
        ):
            raise ValueError("Incomplete policy review")
        enabled = {}
        for mode, row in decision.items():
            if row["name"] == BASE or not verdict[mode]["passed"]:
                continue
            p = Policy(**row)
            if p not in experiments(mode) or verdict[mode]["frozen"] != p.name:
                raise ValueError("Unknown policy")
            model = None
            if p.scoring == "learned":
                if f"{mode}_challenger.txt" not in files:
                    raise ValueError("Missing signed-off challenger")
                model = lgb.Booster(model_file=str(folder / f"{mode}_challenger.txt"))
                if model.feature_name() != list(FIELDS):
                    raise ValueError("Challenger schema mismatch")
            enabled[mode] = (p, model)
        with self.lock:
            self.enabled = enabled

    def rollback(self):
        with self.lock:
            self.enabled = {}

    def _optional(self, q, mode, limit):
        choice = getattr(self, "enabled", {}).get(mode)
        if choice:
            try:
                out, _ = run_policy(self, q, *choice, limit=limit)
                if (
                    len(out.ids)
                    and np.isfinite(out.scores).all()
                    and eligible(out.ids, q, self.engine.release).all()
                ):
                    return out
            except (ValueError, RuntimeError, ArithmeticError, lgb.basic.LightGBMError) as exc:
                warnings.warn(
                    f"Restoring Notebook 08 for {mode}: {exc}", RuntimeWarning, stacklevel=2
                )
            self.enabled.pop(mode, None)
        return None

    def movie(self, q, policy, limit=10):
        return self._optional(q, "movie", limit) or super().movie(q, policy, limit)

    def personal(self, q, sparse_limit, limit=10, replay=False):
        return self._optional(q, "personal", limit) or super().personal(
            q, sparse_limit, limit, replay
        )
