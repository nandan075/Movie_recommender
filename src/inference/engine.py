"""Resident CPU inference with frozen ranking weights and independent semantic retrieval."""
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from time import time

import lightgbm as lgb
import numpy as np
import pandas as pd

from src.artifacts import read_json
from src.evaluation.ann06 import restore_ann
from src.evaluation.protocol import Query, available, eligible
from src.models.content import Content
from src.models.factorization import Factors
from src.ranking.hybrid import Hybrid, FEATURES
from src.ranking.optimized_retrieval import Retrieval, SourceLists
from src.ranking.retrieval06 import FastRetriever, validate_query
from src.ranking.features07 import Features07, NAMES, INDEX
from src.ranking.training07 import LIGHT_NAMES, predict
from src.inference.artifacts import verify, source_digest, STAGES
from src.inference.schemas import Interaction, Recommendation, integer, terms

LANGUAGE = dict(english="en", telugu="te", hindi="hi", tamil="ta", malayalam="ml",
                kannada="kn", bengali="bn", marathi="mr", japanese="ja", french="fr",
                spanish="es", german="de", korean="ko", chinese="zh", punjabi="pa", urdu="ur")
SCHEMAS = dict(movie=list(NAMES), linear=list(LIGHT_NAMES), personal=list(FEATURES))


@dataclass
class Result:
    pool: np.ndarray
    shortlist: np.ndarray
    ids: np.ndarray
    scores: np.ndarray
    strategy: str
    stage_scores: np.ndarray | None = None
    final_scores: np.ndarray | None = None
    semantic_count: int = 0


def position(ids, subset):
    order = np.argsort(ids)
    return order[np.searchsorted(ids[order], subset)]


class RecommendationEngine:
    @classmethod
    def from_artifacts(cls, artifact_dir, *, allow_smoke=False):
        root = Path(artifact_dir)
        info = read_json(root / "manifest.json")
        if info["stage"] != "cinematch" or info["status"] != "complete" or (info["smoke"] and not allow_smoke):
            raise ValueError("Expected a complete CineMatch release")
        verify(root, info["artifacts"])
        if read_json(root / "feature_schema.json") != SCHEMAS:
            raise ValueError("Incompatible feature schema")
        for name, expected in info["runtime_sources"].items():
            file = Path(__file__).resolve().parents[2] / (name.replace(".", "/") + ".py")
            if source_digest(file.read_text(encoding="utf-8")) != expected:
                raise ValueError(f"Runtime version mismatch: {name}")
        return cls({stage: root / stage for stage in STAGES}, read_json(root / "model_config.json"))

    def __init__(self, paths, config):
        self.config = config
        self.lock = RLock()
        prep, content, factors, four, _, six, seven = (paths[s] for s in STAGES)
        catalogue = pd.read_parquet(prep / "catalogue.parquet")
        mapping = pd.read_parquet(six / "canonical_movie_ids.parquet", columns=["movie_id", "key"])
        if any(not np.array_equal(catalogue[k], mapping[k]) for k in ("movie_id", "key")):
            raise ValueError("Canonical movie mapping differs from Notebook 06")
        release = available(catalogue)
        self.content = Content.load(content, catalogue, release, config["threads"])
        self.factors = Factors(factors, release)
        self.cold = self.factors.counts == 0
        self.base = Hybrid(catalogue, self.content, self.factors, config["hybrid"])
        end = read_json(prep / "preprocessing_report.json")["windows"]["base_train"]["last"]
        legacy = Retrieval(self.base, prep, end, {**config["legacy"], "use_gpu": False})
        self.engine = FastRetriever(legacy, {**config["retriever"], "faiss_device": "cpu"})
        restore_ann(self.engine, config["ann"], six)
        self.features = Features07(self.engine)
        self.personal_model = lgb.Booster(model_file=str(four / "personal_lightgbm.txt"))
        self.movie_model = lgb.Booster(model_file=str(seven / config["ranker"]))
        self.first = config["first"]
        if isinstance(self.first, dict) and "model" in self.first:
            self.first = lgb.Booster(model_file=str(seven / "movie_first.txt"))
            if self.first.feature_name() != list(LIGHT_NAMES):
                raise ValueError("Unexpected first-stage features")
        elif isinstance(self.first, dict):
            if len(self.first["coef"]) != len(LIGHT_NAMES) or not np.isfinite(
                    self.first["coef"] + [self.first["intercept"]]).all():
                raise ValueError("Invalid first-stage coefficients")
        elif self.first not in LIGHT_NAMES:
            raise ValueError("Unknown first stage")
        if self.movie_model.feature_name() != list(NAMES) or self.personal_model.feature_name() != list(FEATURES):
            raise ValueError("Incompatible ranker feature order")

    def health(self):
        return dict(ready=True, version=self.config["version"], movies=len(self.cold),
                    semantic_rows=int(self.engine.index.ntotal), smoke=self.config["smoke"])

    def _rank(self, q, pool, ids, scores, strategy, limit, stage=None, semantic_count=0):
        ranked = self.base.sort(ids, scores, limit)
        used = np.where(np.isfinite(scores), scores, self.base.fallback(ids))
        return Result(pool, ids, ranked, used[position(ids, ranked)], strategy, stage, scores, semantic_count)

    def _semantic(self, q, n, cold_only=False):
        profile = self.content.semantic_profile(q)
        return self.engine.semantic(q, profile, n, extra=self.cold if cold_only else None)

    def movie(self, q, policy, limit=10):
        validate_query(q, len(self.cold))
        spec = self.config["retrieval"]
        ids, lists, _, _ = self.engine.pool(q, spec)
        anchor = q.anchors[0]
        no_cf = self.cold[anchor] or self.factors.movie_rows[anchor] < 0
        k, added = spec["k"], 0
        if policy != "rollback" and no_cf:
            # Cosine scores are comparable across all members, irrespective of factor availability.
            neighbors, _ = self._semantic(q, k)
            union = np.union1d(neighbors, ids)
            scores = self.engine.embeddings[union] @ self.content.semantic_profile(q)
            ids = self.base.sort(union, scores, k)
            return self._rank(q, ids, ids, scores[position(union, ids)], "content", limit,
                              semantic_count=len(neighbors))
        if policy.startswith("reserve_"):
            quota = round(k * int(policy.split("_")[1]) / 100)
            neighbors, similarities = self._semantic(q, quota, cold_only=True)
            # Reserve positions only in retrieval. Underfilled reserves return to hybrid retrieval.
            hybrid = ids[~np.isin(ids, neighbors)]
            # Interleave retrieval ranks so source membership does not imply last place
            # in the fusion_order feature. Preserve both within-source orders.
            size = min(k, len(neighbors) + len(hybrid))
            slots = np.zeros(size, bool)
            if len(neighbors):
                slots[((np.arange(len(neighbors)) + .5) * size / len(neighbors)).astype(int)] = True
            ids = np.empty(size, np.int32)
            ids[slots], ids[~slots] = neighbors, hybrid[:size - len(neighbors)]
            sources = {key: (row, lists.scores[key]) for key, row in lists.items()}
            sources["semantic"] = (neighbors, similarities)
            lists = SourceLists(sources)
            added = len(neighbors)
        if not len(ids):
            return Result(ids, ids, ids, np.empty(0), policy)
        light = self.features.light(q, ids, lists, None)
        if added and not light[slots, INDEX["semantic_present"]].all():
            raise ValueError("Semantic candidates lost source indicators")
        stage = predict(self.first, light)
        short = self.base.sort(ids, stage, self.config["shortlist"])
        rich = self.features.rich(q, short, light[position(ids, short)], None)
        if np.isinf(rich).any() or not np.isfinite(stage).all():
            raise ValueError("Invalid movie feature or prediction")
        scores = predict(self.movie_model, rich)
        return self._rank(q, ids, short, scores, "nb7_" + policy, limit, stage, added)

    def personal(self, q, sparse_limit, limit=10, replay=False):
        validate_query(q, len(self.cold))
        if not replay and not q.anchors and not (
                q.user in self.factors.user_rows and q.history_size >= self.base.config["min_history"]):
            ids = self.factors.popularity(q, self.base.config["candidates_per_source"])
            return self._rank(q, ids, ids, self.base.fallback(ids), "popular", limit)
        if not replay and q.anchors and q.history_size <= sparse_limit:
            ids, _ = self._semantic(q, self.base.config["candidates_per_source"])
            if len(ids):
                scores = self.engine.embeddings[ids] @ self.content.semantic_profile(q)
                return self._rank(q, ids, ids, scores, "liked_content", limit)
        ids = self.base.candidates(q)
        if not len(ids):
            return Result(ids, ids, ids, np.empty(0), "nb4")
        scores = self.base.model_scores(self.personal_model, q, ids, self.base.features(q, ids))
        return self._rank(q, ids, ids, scores, "nb4", limit)

    def _id(self, movie):
        return integer(movie, 0, len(self.cold) - 1, "movie_id")

    def _response(self, result):
        return [Recommendation(movie_id=int(movie), rank=i, score=float(score), strategy=result.strategy,
                               model_version=self.config["version"])
                for i, (movie, score) in enumerate(zip(result.ids, result.scores, strict=True), 1)]

    def _limit(self, limit):
        return integer(limit, 1, self.config["max_limit"], "limit")

    def recommend_similar(self, movie_id: int, limit: int = 10) -> list[Recommendation]:
        q = Query(self._id(movie_id), (movie_id,), cutoff=int(time()))
        with self.lock:
            return self._response(self.movie(q, self.config["policy"], self._limit(limit)))

    def recommend_for_user(self, user_history: list[Interaction | dict], limit: int = 10,
                           user_id: int | None = None) -> list[Recommendation]:
        if not isinstance(user_history, (list, tuple)) or len(user_history) > 100000:
            raise ValueError("Expected a sequence of interactions")
        uid = -1 if user_id is None else integer(user_id, 1, 2**63 - 1, "user_id")
        now = int(time())
        rows = {}
        for item in user_history:
            try:
                event = Interaction(**item) if isinstance(item, dict) else item
            except TypeError as e:
                raise ValueError("Invalid interaction fields") from e
            if not isinstance(event, Interaction) or type(event.rating) not in (float, int) or not 0.5 <= event.rating <= 5:
                raise ValueError("Expected an interaction with rating in [0.5, 5]")
            key = self._id(event.movie_id)
            integer(event.timestamp, 0, now, "timestamp")
            if key not in rows or rows[key].timestamp <= event.timestamp:
                rows[key] = event
        liked = [r.movie_id for r in sorted(rows.values(), key=lambda x: x.timestamp)
                 if r.rating >= self.base.config["positive_rating"] and self.engine.release[r.movie_id] <= now]
        q = Query(uid, tuple(liked[-self.base.config["history_anchors"]:]), uid,
                  np.asarray(list(rows), np.int32), cutoff=now, history_size=len(rows))
        with self.lock:
            return self._response(self.personal(q, self.config["sparse_limit"], self._limit(limit),
                                                replay=self.config["replay_personal"]))

    def recommend_for_new_user(self, genres=(), languages=(), favorites=(), limit: int = 10) -> list[Recommendation]:
        limit = self._limit(limit)
        genres = terms(genres)
        languages = {LANGUAGE.get(x, x) for x in terms(languages)}
        if not isinstance(favorites, (tuple, list)) or len(favorites) > 50:
            raise ValueError("Provide up to 50 favorite IDs")
        q = Query(-1, tuple(dict.fromkeys(self._id(i) for i in favorites)), -1, cutoff=int(time()))
        with self.lock:
            if q.anchors:
                ids, _ = self._semantic(q, max(limit, self.base.config["candidates_per_source"]))
            elif genres or languages:
                ids = self.factors.popular[:len(self.factors.movie_ids)]
                ids = ids[eligible(ids, q, self.engine.release)]
            else:
                ids = self.factors.popularity(q, limit)
            if languages:
                ids = ids[np.isin(self.base.languages[ids], list(languages))]
            if genres:
                ids = np.asarray([i for i in ids if self.base.normalized(int(i))["genres"] & genres], np.int32)
            scores = self.engine.embeddings[ids] @ self.content.semantic_profile(q) if q.anchors else self.base.fallback(ids)
            strategy = "favorites" if q.anchors else ("filtered_popular" if genres or languages else "popular")
            return self._response(self._rank(q, ids, ids, scores, strategy, limit))

    def get_popular_movies(self, limit: int = 10) -> list[Recommendation]:
        return self.recommend_for_new_user(limit=limit)
