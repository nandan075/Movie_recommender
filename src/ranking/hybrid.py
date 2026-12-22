"""Shared candidates, feature construction and separate LambdaRank modes."""
from functools import lru_cache
import time

import lightgbm as lgb
import numpy as np
import pandas as pd
from tqdm.auto import tqdm

from src.artifacts import write_json
from src.evaluation.protocol import report_rankings, top_ids

FEATURES = (
    "semantic", "cf_similarity", "predicted_rating", "genre", "keywords", "cast",
    "directors", "same_language", "year_gap", "log_popularity", "rating_count",
    "metadata_fields", "has_overview", "item_cf_available", "semantic_available",
    "cf_similarity_available", "rating_available",
)
ABLATIONS = {
    "without_semantic": {"semantic", "semantic_available"},
    "without_collaborative": {"cf_similarity", "predicted_rating", "item_cf_available",
                              "cf_similarity_available", "rating_available"},
    "without_metadata": {"genre", "keywords", "cast", "directors", "same_language", "year_gap",
                         "metadata_fields", "has_overview"},
}
APPROACHES = ("popularity", "tfidf", "sentence_bert", "matrix_factorization", "weighted", "lightgbm")


class Hybrid:
    def __init__(self, catalogue, content, factors, config):
        self.catalogue, self.content, self.factors, self.config = catalogue, content, factors, config
        self.languages = catalogue.original_language.to_numpy()
        self.years = catalogue.year.to_numpy(dtype=np.float32, na_value=np.nan)
        self.columns = {name: catalogue[name].to_numpy() for name in ("genres", "keywords", "cast", "directors")}
        self.metadata = catalogue.metadata_fields.to_numpy()
        self.has_overview = catalogue.has_overview.to_numpy()
        self.in_tmdb = catalogue.in_tmdb.to_numpy()
        self.in_movielens = catalogue.in_movielens.to_numpy()
        self.tmdb_ids = np.flatnonzero(self.in_tmdb).astype(np.int32)
        self.movielens_ids = np.flatnonzero(self.in_movielens).astype(np.int32)
        self.weights = np.asarray(config["weighted_weights"], dtype=float)
        if self.weights.shape != (3,) or np.any(~np.isfinite(self.weights)) or np.any(self.weights < 0):
            raise ValueError("Set three finite, nonnegative semantic, collaborative and popularity weights.")
        if self.weights[2] <= 0:
            raise ValueError("Popularity needs positive weight to handle missing semantic and collaborative scores.")
        self.id_rank = np.empty(len(catalogue), np.int32)
        self.id_rank[factors.popular] = np.arange(len(catalogue), dtype=np.int32)
        self.normalized = lru_cache(maxsize=65_536)(self._metadata_sets)

    def _metadata_sets(self, movie):
        return {name: frozenset(value.casefold() for value in values[movie])
                for name, values in self.columns.items()}

    def candidates(self, query):
        k = self.config["candidates_per_source"]
        semantic = self.content.semantic_candidates(query, k)
        extra = np.empty(0, np.int32)
        if query.user is None and len(query.anchors) == 1:
            movie = query.anchors[0]
            if self.in_tmdb[movie] and not self.in_movielens[movie] and not self.in_movielens[semantic].any():
                extra = self.content.semantic_subset(query, self.movielens_ids, min(5, k))
            if self.in_movielens[movie] and not self.in_tmdb[movie] and not self.in_tmdb[semantic].any():
                extra = self.content.semantic_subset(query, self.tmdb_ids, min(5, k))
        return np.unique(np.concatenate([
            semantic, extra,
            self.factors.candidates(query, k, min_history=self.config["min_history"]),
            self.factors.popularity(query, k),
        ])).astype(np.int32)

    def pair_features(self, anchors, ids):
        values = {name: np.full(len(ids), np.nan, np.float32)
                  for name in ("genre", "keywords", "cast", "directors", "same_language", "year_gap")}
        if not anchors:
            return values
        metadata = [self.normalized(anchor) for anchor in anchors]
        for index, movie in enumerate(ids):
            movie_metadata = self.normalized(int(movie))
            for feature, column in (("genre", "genres"), ("keywords", "keywords"),
                                    ("cast", "cast"), ("directors", "directors")):
                words = movie_metadata[column]
                matches = [len(words & anchor[column]) / len(words | anchor[column])
                           for anchor in metadata if words and anchor[column]]
                if matches:
                    values[feature][index] = max(matches)
        anchor_langs = {self.languages[anchor] for anchor in anchors} - {"und"}
        if anchor_langs:
            values["same_language"] = np.where(
                self.languages[ids] != "und", np.isin(self.languages[ids], list(anchor_langs)), np.nan)
        anchor_years = self.years[list(anchors)]
        anchor_years = anchor_years[np.isfinite(anchor_years)]
        if len(anchor_years):
            values["year_gap"] = np.abs(self.years[ids, None] - anchor_years).min(axis=1)
        return values

    def features(self, query, ids):
        profile = self.content.semantic_profile(query)
        semantic = self.content.embeddings[ids] @ profile if profile is not None else np.full(len(ids), np.nan)
        cf, rating = self.factors.scores(query, ids, min_history=self.config["min_history"])
        counts = self.factors.counts[ids]
        values = dict(semantic=semantic, cf_similarity=cf, predicted_rating=rating, rating_count=counts,
                      log_popularity=np.log1p(counts), metadata_fields=self.metadata[ids],
                      has_overview=self.has_overview[ids], item_cf_available=self.factors.movie_rows[ids] >= 0,
                      semantic_available=np.isfinite(semantic), cf_similarity_available=np.isfinite(cf),
                      rating_available=np.isfinite(rating))
        values.update(self.pair_features(query.anchors, ids))
        return pd.DataFrame(values, columns=FEATURES, dtype=np.float32)

    def baseline_scores(self, query, ids, frame):
        lex_profile = self.content.lexical_profile(query)
        lexical = ((self.content.tfidf[ids] @ lex_profile.T).toarray().ravel() if lex_profile is not None
                   else np.full(len(ids), np.nan))
        semantic = frame.semantic.to_numpy()
        cf = frame.cf_similarity.to_numpy()
        rating = frame.predicted_rating.to_numpy()
        # Personalized MF uses a rating estimate first, then item similarity for sparse histories.
        collab = np.where(np.isfinite(rating), np.clip((rating - 0.5) / 4.5, 0, 1), (cf + 1) / 2)
        components = np.column_stack(((semantic + 1) / 2, collab,
                                      np.clip(frame.log_popularity.to_numpy()
                                              / max(float(np.log1p(self.factors.counts.max())), 1), 0, 1)))
        mask = np.isfinite(components)
        weighted = np.where(mask, components, 0) @ self.weights / (mask @ self.weights)
        return {"popularity": self.fallback(ids), "tfidf": lexical, "sentence_bert": semantic,
                "matrix_factorization": collab, "weighted": weighted}

    def fallback(self, ids):
        # Unique deterministic tie-breaks are based on base-training counts and movie ID.
        return -self.id_rank[ids].astype(np.float64) / len(self.catalogue)

    def sort(self, ids, scores, k):
        scores = np.asarray(scores, dtype=np.float64)
        if len(scores):
            fallback = self.fallback(ids)
            finite = np.isfinite(scores)
            bottom = scores[finite].min() - 1 if finite.any() else 0
            scores = np.where(finite, scores + fallback * 1e-12, fallback + bottom)
        return top_ids(ids, scores, k)

    def rank(self, query, k, booster=None):
        ids = self.candidates(query)
        if not len(ids):
            return ids
        frame = self.features(query, ids)
        scores = (self.baseline_scores(query, ids, frame)["weighted"] if booster is None
                  else self.model_scores(booster, query, ids, frame))
        return self.sort(ids, scores, k)

    def model_scores(self, booster, query, ids, frame):
        usable = frame[["semantic", "cf_similarity", "predicted_rating", "genre", "keywords",
                        "cast", "directors", "same_language", "year_gap"]].notna().any(axis=1).to_numpy()
        if not usable.any():
            return self.fallback(ids)
        values = booster.predict(frame[booster.feature_name()], num_threads=1)
        return np.where(usable, values, np.nan)


def training_groups(engine, queries):
    data, labels, sizes = [], [], []
    for query in tqdm(queries, desc="Ranker fitting groups"):
        ids = engine.candidates(query)
        relevance = np.isin(ids, list(query.relevant)).astype(np.int8)
        if len(relevance) >= 2 and 0 < relevance.sum() < len(relevance):
            data.append(engine.features(query, ids))
            labels.append(relevance)
            sizes.append(len(ids))
    if not sizes:
        raise ValueError("No ranker training group has both a retrieved positive and an unlabeled candidate.")
    return pd.concat(data, ignore_index=True), np.concatenate(labels), sizes


def fit_rankers(engine, queries, path, mode, config):
    frame, labels, sizes = training_groups(engine, queries)
    models = {}
    for name, removed in {"lightgbm": set(), **(ABLATIONS if config["ablation"] else {})}.items():
        columns = [col for col in FEATURES if col not in removed]
        ranker = lgb.LGBMRanker(objective="lambdarank", metric="ndcg", device_type="cpu",
                               n_estimators=config["iterations"], learning_rate=config["rank_lr"],
                               num_leaves=config["num_leaves"], min_child_samples=config["min_child_samples"],
                               max_bin=127, random_state=config["seed"], deterministic=True,
                               force_col_wise=True, verbosity=-1, n_jobs=config["threads"])
        ranker.fit(frame[columns], labels, group=sizes,
                   callbacks=[lgb.log_evaluation(period=0)])
        ranker.booster_.save_model(str(path / f"{mode}_{name}.txt"))
        models[name] = lgb.Booster(model_file=str(path / f"{mode}_{name}.txt"))
    schema = {"columns": list(FEATURES), "dtype": "float32", "missing": "NaN",
              "group": "one anchor movie or user per query", "labels": {"0": "unlabeled", "1": "held-out like"},
              "training_queries_total": len(queries), "training_groups": len(sizes),
              "training_rows": len(labels), "retrieved_training_positives": int(labels.sum()),
              "ablations": {name: sorted(removed) for name, removed in ABLATIONS.items() if name in models}}
    write_json(path / f"{mode}_feature_schema.json", schema)
    return models, schema


def evaluate(engine, queries, models, config):
    k = max(config["ks"])
    approaches = (*APPROACHES, *(name for name in models if name != "lightgbm"))
    ranks, latencies = ({name: [] for name in approaches} for _ in range(2))
    candidates = []
    retrieval_times = []
    for query in tqdm(queries, desc="Evaluate common candidates"):
        start = time.perf_counter()
        ids = engine.candidates(query)
        elapsed = time.perf_counter() - start
        retrieval_times.append(elapsed)
        candidates.append(set(ids))
        start = time.perf_counter()
        features = engine.features(query, ids)
        baselines = engine.baseline_scores(query, ids, features)
        feature_time = time.perf_counter() - start
        for name, scores in baselines.items():
            start = time.perf_counter()
            ranks[name].append(engine.sort(ids, scores, k))
            latencies[name].append(elapsed + feature_time + time.perf_counter() - start)
        for name, booster in models.items():
            start = time.perf_counter()
            scores = engine.model_scores(booster, query, ids, features)
            ranks[name].append(engine.sort(ids, scores, k))
            latencies[name].append(elapsed + feature_time + time.perf_counter() - start)
    return {
        "candidate_recall": float(np.mean([len(query.relevant & pool) / len(query.relevant)
                                          for query, pool in zip(queries, candidates, strict=True)])),
        "candidate_latency_ms": {f"p{p}": float(np.percentile(retrieval_times, p) * 1000) for p in (50, 95)},
        "approaches": {name: report_rankings(queries, result, engine.catalogue, config,
                                            times=latencies[name], cold_items=engine.factors.movie_rows < 0,
                                            cold_users=engine.factors.user_rows) for name, result in ranks.items()},
    }
