"""Exact legacy feature path and candidate-aligned ranking signals."""
from dataclasses import dataclass
from functools import lru_cache
from time import perf_counter

import numpy as np
from scipy import sparse

from src.evaluation.protocol import top_ids, eligible
from src.ranking.hybrid import FEATURES
from src.ranking.optimized_retrieval import SOURCES, EMPTY
from src.ranking.optimized_ranker import candidate_features, optimized_scores
from src.ranking.ranker06 import FEATURES06, FeatureBuilder, score06
from src.ranking.retrieval06 import SOURCE_WEIGHT, validate_query


def elapsed(start):
    return (perf_counter() - start) * 1000


def ranks(ids, ordered):
    if not len(ordered):
        return np.zeros(len(ids), np.int32)
    order = np.argsort(ordered)
    positions = np.searchsorted(ordered[order], ids).clip(max=len(order) - 1)
    return np.where(ordered[order[positions]] == ids, order[positions] + 1, 0)


def legacy_sources(engine, query, mode, depth, history, fast):
    legacy = engine.legacy
    lists, profile = {}, {}
    co = None
    for name in legacy.source_names(mode):
        start = perf_counter()
        if fast and name in {"genre", "metadata", "cooccurrence"}:
            if name == "metadata":
                lexical = legacy.content.lexical_profile(query)
                row = lexical @ legacy.metadata if lexical is not None else None
            elif name == "cooccurrence":
                co = row = legacy.cooccurrence(query)
            else:
                row = legacy.genre(query)
            if row is None:
                ids = EMPTY
            else:
                keep = eligible(row.indices, query, engine.release) & (row.data > 0)
                ids = top_ids(row.indices[keep], row.data[keep], depth)
        else:
            ids = legacy.source(query, name, depth, history)[0]
        lists[name] = ids
        profile[name] = elapsed(start)
    return lists, co, profile


class LegacyFeatures:
    """Full untruncated casefolded sets, independent of Notebook 06's hashed metadata."""
    def __init__(self, engine):
        self.engine = engine
        self.fields = ("genres", "keywords", "cast", "directors")
        self.tokens = lru_cache(maxsize=60000)(self._tokens)
        self.codes = {}
        self.pop = np.log1p(engine.factors.counts).astype(np.float32)

    def _tokens(self, movie):
        fields = self.engine.base.normalized(movie)
        return tuple(np.asarray([self.codes.setdefault(token, len(self.codes) + 1) for token in fields[field]],
                                dtype=np.int32) for field in self.fields)

    def pairs(self, anchors, ids):
        fields = ("genre", "keywords", "cast", "directors", "same_language", "year_gap")
        result = {key: np.full(len(ids), np.nan, np.float32) for key in fields}
        if not anchors or not len(ids):
            return result
        movies = [self.tokens(int(movie)) for movie in ids]
        for j, column in enumerate(zip(*movies)):
            lengths = np.fromiter(map(len, column), np.int32)
            if not lengths.any():
                continue
            values = np.concatenate(column)
            owners = np.repeat(np.arange(len(ids)), lengths)
            for anchor in anchors:
                terms = self.tokens(int(anchor))[j]
                if len(terms):
                    common = np.bincount(owners[np.isin(values, terms)], minlength=len(ids))
                    similarity = np.where(lengths, common / (lengths + len(terms) - common), np.nan)
                    result[fields[j]] = np.fmax(result[fields[j]], similarity)
        base = self.engine.base
        langs = set(base.languages[list(anchors)]) - {"und"}
        if langs:
            result["same_language"] = np.where(base.languages[ids] != "und",
                                               np.isin(base.languages[ids], list(langs)), np.nan)
        years = base.years[list(anchors)]
        years = years[np.isfinite(years)]
        if len(years):
            result["year_gap"] = np.abs(base.years[ids, None] - years).min(axis=1)
        return result

    def matrix(self, query, ids, lists, history, co, names):
        base, legacy = self.engine.base, self.engine.legacy
        factors = self.engine.factors
        rows = factors.movie_rows[ids]
        warm = rows >= 0
        shrunk = np.full(len(ids), np.nan, np.float32)
        shrunk[warm] = factors.baseline_mean + factors.baseline_item[rows[warm]]
        cf, rating = factors.scores(query, ids, min_history=base.config["min_history"])
        emb = self.engine.embeddings[ids]
        vector = legacy.content.semantic_profile(query)
        semantic = emb @ vector if vector is not None else np.nan
        profile = legacy.profile(query, history) if query.user is not None else None
        co_values = co[:, ids].toarray().ravel()
        available = (legacy.degrees[ids] > 0) & any(legacy.degrees[a] for a in query.anchors)
        values = dict(semantic=semantic, cf_similarity=cf, predicted_rating=rating,
                      rating_count=factors.counts[ids], log_popularity=self.pop[ids],
                      metadata_fields=base.metadata[ids], has_overview=base.has_overview[ids],
                      item_cf_available=warm, semantic_available=np.isfinite(semantic),
                      cf_similarity_available=np.isfinite(cf), rating_available=np.isfinite(rating),
                      base_shrunk_rating=shrunk, profile_cosine=emb @ profile if profile is not None else np.nan,
                      cooccurrence_similarity=np.where(available, co_values, np.nan),
                      retrieval_source_count=np.zeros(len(ids), np.float32))
        values["profile_available"] = np.isfinite(values["profile_cosine"])
        values.update(self.pairs(query.anchors, ids))
        for name in SOURCES:
            rank = ranks(ids, lists.get(name, EMPTY))
            values[name + "_retrieved"] = rank > 0
            values[name + "_rank"] = np.where(rank, rank, np.nan)
            values["retrieval_source_count"] += rank > 0
        out = np.empty((len(ids), len(names)), np.float32)
        for j, name in enumerate(names):
            out[:, j] = values[name]
        return out


def frozen05(ctx, query, ids, history, fast):
    model = ctx.models["05"]
    names = model.feature_name()
    lists, co, times = legacy_sources(ctx.engine, query, ctx.mode, ctx.depth05, history, fast)
    start = perf_counter()
    if fast:
        matrix = ctx.legacy.matrix(query, ids, lists, history, co, names)
    else:
        frame = candidate_features(ctx.engine.legacy, query, ids, lists, history)
        matrix = frame[names].to_numpy(dtype=np.float32)
    times["matrix"] = elapsed(start)
    start = perf_counter()
    if not fast:
        scores = optimized_scores(ctx.engine.legacy, model, query, ids, lists, history, frame=frame)
    elif not len(ids) or (query.user is not None and not query.anchors and query.user not in ctx.engine.factors.user_rows):
        scores = ctx.engine.base.fallback(ids)
    else:
        scores = model.predict(matrix, num_threads=1)
    times["prediction"] = elapsed(start)
    return matrix, scores, lists, times


LIGHT = ("semantic", "cf_similarity", "predicted_rating", "log_popularity", "has_factor",
         "fusion_order", "source_count", "rrf", "weighted", "history_cosine", "recent_cosine",
         "user_factor", "history_size", "missing_cf", "missing_semantic")
SOURCE = tuple(f"{s}_{attr}" for s in SOURCE_WEIGHT for attr in ("rank", "score", "present"))
RICH = ("genre", "keywords", "cast", "directors", "same_language", "year_gap", "overview_cosine",
        "cooccurrence", "conditional_cooccurrence", "relative_popularity", "semantic_z", "semantic_pool_rank",
        "agreement", "metadata_fields", "has_overview", "missing_rating", "missing_genre", "missing_metadata",
        "cold", "base_rating", "novelty", "mean_cosine", "max_cosine", "rating_cosine", "latent_history",
        "genre_preference", "language_preference", "history_popularity_gap", "liked_cooccurrence", "content_score")
NAMES = LIGHT + SOURCE + RICH
INDEX = {name: i for i, name in enumerate(NAMES)}


def matrix(values, columns, n):
    out = np.empty((n, len(columns)), dtype=np.float32)
    for j, name in enumerate(columns):
        out[:, j] = values[name]
    return out


@dataclass
class Group:
    query: object
    ids: np.ndarray
    x: np.ndarray
    y: np.ndarray
    old_score: np.ndarray
    natural: int

    def take(self, idx):
        return Group(self.query, self.ids[idx], self.x[idx], self.y[idx], self.old_score[idx], len(idx))


class Features07:
    def __init__(self, engine):
        self.engine = engine
        self.original = FeatureBuilder(engine)
        self.legacy = LegacyFeatures(engine)
        self.overviews = engine.catalogue.overview.to_numpy()
        self.words = lru_cache(maxsize=40000)(self._overview)

    def _overview(self, movie):
        text = self.overviews[movie]
        return set(text.casefold().split()) if isinstance(text, str) else set()

    def light(self, query, ids, lists, history):
        engine = self.engine
        factors = engine.factors
        sim, rating = factors.scores(query, ids, min_history=engine.base.config["min_history"])
        emb = engine.embeddings[ids]
        semantic = engine.legacy.content.semantic_profile(query)
        _, profile, short, _ = engine.contexts(query, history)
        values = dict(semantic=emb @ semantic if semantic is not None else np.nan,
                      cf_similarity=sim, predicted_rating=rating, log_popularity=self.legacy.pop[ids],
                      has_factor=factors.movie_rows[ids] >= 0, user_factor=query.user in factors.user_rows,
                      fusion_order=np.arange(1, len(ids) + 1) / max(1, len(ids)),
                      history_cosine=emb @ profile if profile is not None else np.nan,
                      recent_cosine=emb @ short if short is not None else np.nan,
                      history_size=np.log1p(query.history_size), missing_cf=~np.isfinite(sim),
                      missing_semantic=semantic is None)
        for key in ("rrf", "weighted", "source_count"):
            values[key] = np.zeros(len(ids), np.float32)
        for name, weight in SOURCE_WEIGHT.items():
            rank = ranks(ids, lists.get(name, EMPTY))
            hit = rank > 0
            scaled = np.full(len(ids), np.nan, np.float32)
            if hit.any():
                scores = lists.scores[name]
                span = np.ptp(scores)
                scaled[hit] = ((scores[rank[hit] - 1] - scores.min()) / span if span else 1.)
            values[name + "_rank"] = np.where(hit, rank / max(1, len(lists.get(name, EMPTY))), np.nan)
            values[name + "_score"] = scaled
            values[name + "_present"] = hit
            values["source_count"] += hit
            values["rrf"] += hit / (60 + rank)
            values["weighted"] += weight * np.nan_to_num(scaled)
        return matrix(values, LIGHT + SOURCE, len(ids))

    def rich(self, query, ids, light, history):
        engine, legacy = self.engine, self.engine.legacy
        factors = engine.factors
        values = self.legacy.pairs(query.anchors, ids)
        semantic = light[:, INDEX["semantic"]]
        finite = np.isfinite(semantic)
        z = np.full(len(ids), np.nan, np.float32)
        rank = z.copy()
        if finite.any():
            part = semantic[finite]
            z[finite] = (part - part.mean()) / max(part.std(), 1e-6)
            rank[finite] = np.argsort(np.argsort(-part, kind="stable"), kind="stable") + 1
        anchors = [self.words(int(a)) for a in query.anchors if self.words(int(a))]
        overview = np.full(len(ids), np.nan, np.float32)
        if anchors:
            for j, movie in enumerate(ids):
                words = self.words(int(movie))
                if words:
                    overview[j] = max(len(words & a) / np.sqrt(len(words) * len(a)) for a in anchors)
        warm = factors.movie_rows[ids] >= 0
        base_rating = np.full(len(ids), np.nan, np.float32)
        base_rating[warm] = factors.baseline_mean + factors.baseline_item[factors.movie_rows[ids[warm]]]
        cf = light[:, INDEX["cf_similarity"]]
        pop = self.legacy.pop[ids]
        context = list(query.anchors)
        liked = list(history.movies) if history is not None else context
        interaction = np.full(len(ids), np.nan, np.float32)
        conditional = interaction.copy()
        support = legacy.degrees[ids] > 0
        for anchor in context:
            degree = legacy.degrees[anchor]
            if degree:
                counts = (legacy.by_item.getrow(anchor) @ legacy.by_user)[:, ids].toarray().ravel()
                interaction[support] = np.fmax(interaction[support], counts[support] /
                                               np.sqrt(float(degree) * legacy.degrees[ids[support]]))
                conditional[support] = np.fmax(conditional[support], counts[support] / degree)
        values.update(semantic_z=z, semantic_pool_rank=rank, overview_cosine=overview,
                      cooccurrence=interaction, conditional_cooccurrence=conditional,
                      relative_popularity=pop - self.legacy.pop[context].mean() if context else np.nan,
                      agreement=semantic * cf, metadata_fields=engine.base.metadata[ids],
                      has_overview=engine.has_overview[ids], missing_rating=~np.isfinite(light[:, INDEX["predicted_rating"]]),
                      missing_genre=~np.isfinite(values["genre"]), missing_metadata=engine.base.metadata[ids] == 0,
                      cold=~warm, base_rating=base_rating, novelty=self.original.novelty[ids])
        for name in ("mean_cosine", "max_cosine", "rating_cosine", "latent_history", "genre_preference",
                     "language_preference", "history_popularity_gap", "liked_cooccurrence"):
            values[name] = np.nan
        if history is not None and liked:
            dots = engine.embeddings[ids] @ engine.embeddings[liked].T
            values["mean_cosine"], values["max_cosine"] = dots.mean(axis=1), dots.max(axis=1)
            values["rating_cosine"] = dots @ (history.ratings / history.ratings.sum())
            values["history_popularity_gap"] = np.abs(pop - self.legacy.pop[liked].mean())
            profile = engine.contexts(query, history)[3]
            if profile is not None:
                latent = np.full(len(ids), np.nan, np.float32)
                latent[warm] = factors.unit_items[factors.movie_rows[ids[warm]]] @ profile
                values["latent_history"] = latent
            for field, label in (("genres", "genre_preference"), ("original_language", "language_preference")):
                tokens = engine.metadata.tokens[field]
                observed = tokens[liked].ravel()
                terms, counts = np.unique(observed[observed > 0], return_counts=True)
                if len(terms):
                    candidate = tokens[ids]
                    at = np.searchsorted(terms, candidate).clip(max=len(terms) - 1)
                    weights = np.where(terms[at] == candidate, counts[at], 0)
                    values[label] = np.where(engine.metadata.lengths[field][ids], weights.sum(axis=1) / counts.sum(), np.nan)
            warm_liked = [a for a in liked if legacy.degrees[a]]
            if warm_liked:
                aggregate = sparse.csr_matrix(legacy.by_item[warm_liked].sum(axis=0)) @ legacy.by_user
                values["liked_cooccurrence"] = np.where(support, aggregate[:, ids].toarray().ravel() /
                                                         legacy.degrees[warm_liked].sum(), np.nan)
        content = np.column_stack([semantic, values["genre"], values["keywords"], overview, values["same_language"]])
        available = np.isfinite(content).sum(axis=1)
        values["content_score"] = np.divide(np.nansum(content, axis=1), np.maximum(1, available))
        values["content_score"][available == 0] = np.nan
        return np.column_stack([light, matrix(values, RICH, len(ids))]).astype(np.float32, copy=False)
