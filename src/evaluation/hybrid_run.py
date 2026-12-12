"""Train and measure both hybrid modes and exercise catalogue-only queries."""
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from src.artifacts import SPLITS, read_json, write_json
from src.evaluation.plots import importance_plot, metric_plot, movie_record
from src.evaluation.protocol import Query, available, historical_queries
from src.models.content import Content
from src.models.factorization import Factors
from src.ranking.hybrid import APPROACHES, Hybrid, evaluate, fit_rankers


def cross_dataset(engine, models):
    catalogue, factors = engine.catalogue, engine.factors
    masks = {
        "tmdb_only": (catalogue.in_tmdb & ~catalogue.in_movielens).to_numpy(),
        "movielens_only": (~catalogue.in_tmdb & catalogue.in_movielens).to_numpy(),
        "overlap_with_cf": (catalogue.in_tmdb & catalogue.in_movielens).to_numpy() & (factors.movie_rows >= 0),
        "without_ratings": (~catalogue.has_ratings).to_numpy(),
    }
    opposite = {"tmdb_only": catalogue.in_movielens.to_numpy(),
                "movielens_only": catalogue.in_tmdb.to_numpy()}
    examples = {}
    for name, mask in masks.items():
        anchors = np.flatnonzero(mask)
        if not len(anchors):
            examples[name] = {"status": "no anchor in this run"}
            continue
        cross = opposite.get(name)
        if len(anchors) > 24:
            anchors = anchors[np.linspace(0, len(anchors) - 1, 24, dtype=int)]
        for movie in anchors:
            movie = int(movie)
            query = Query(movie, (movie,))
            result = engine.rank(query, 20, models["movie"])
            if movie in result or not len(result):
                raise ValueError(f"Movie query returned no valid recommendations: {movie}")
            # Check semantic reachability separately from whether the final top 20 chose it.
            retrieved = engine.content.semantic_candidates(query, engine.config["candidates_per_source"])
            matching = retrieved[cross[retrieved]] if cross is not None else np.empty(0, dtype=np.int32)
            if cross is not None and not len(matching):
                matching = engine.content.semantic_subset(query, np.flatnonzero(cross).astype(np.int32), 5)
            examples[name] = {"status": "query succeeded",
                              "query": movie_record(catalogue, movie),
                              "recommendations": [movie_record(catalogue, item) for item in result],
                              "cross_source_semantic_candidates": [movie_record(catalogue, item)
                                                                   for item in matching[:5]]}
            if cross is None or len(matching):
                break
    fallback = engine.rank(Query(-1, user=-1), 10, models["personal"])
    if not np.array_equal(fallback, factors.popularity(Query(-1, user=-1), 10)):
        raise ValueError("An unknown user without history must receive the popularity fallback.")
    known = engine.rank(Query(-1, user=-1, anchors=(0,), seen=np.array([0]), history_size=1),
                        10, models["personal"])
    if not len(known) or 0 in known:
        raise ValueError("An unknown user with a seed movie must have unseen recommendations.")
    examples["new_user"] = {"no_history_popularity": [movie_record(catalogue, item) for item in fallback],
                            "seed_movie": movie_record(catalogue, 0),
                            "seeded_recommendations": [movie_record(catalogue, item) for item in known]}
    return examples


def run_hybrid(processed, semantic, mf, path, state, config):
    if config["selection_k"] not in config["ks"]:
        raise ValueError("selection_k must be one of the evaluation cutoffs in ks.")
    if not config["ablation"]:
        for mode in ("movie", "personal"):
            for file in path.glob(f"{mode}_without_*.txt"):
                file.unlink()
            (path / f"{mode}_ablation.png").unlink(missing_ok=True)
    catalogue = pd.read_parquet(processed / "catalogue.parquet")
    release = available(catalogue)
    content = Content.load(semantic, catalogue, release, config["threads"])
    factors = Factors(mf, release)
    engine = Hybrid(catalogue, content, factors, config)
    windows = read_json(processed / "preprocessing_report.json")["windows"]
    fit = read_json(mf / "mf_metrics.json")["fit"]
    if (fit["base_train_end"] != windows["base_train"]["last"]
            or fit["base_dev_end"] != windows["base_dev"]["last"]
            or fit["base_dev_end"] >= windows["rank_train"]["first"]):
        raise ValueError("MF fitting or checkpoint selection overlaps the ranker label period.")
    models, results = {}, {}
    with threadpool_limits(limits=config["threads"], user_api="blas"):
        for mode in ("movie", "personal"):
            training = historical_queries(processed, SPLITS[:2], "rank_train", mode, catalogue, config)
            estimators, schema = fit_rankers(engine, training, path, mode, config)
            models[mode] = estimators["lightgbm"]
            del training
            # Use the same frozen pre-validation histories for both validation and test.
            validation = historical_queries(processed, SPLITS[:3], "validation", mode, catalogue, config)
            val = evaluate(engine, validation, estimators, config)
            selection = str(config["selection_k"])
            winner = max(APPROACHES, key=lambda name: val["approaches"][name]["top_k"][selection]["ndcg"])
            test_queries = historical_queries(processed, SPLITS[:3], "test", mode, catalogue, config)
            test = evaluate(engine, test_queries, estimators, config)
            results[mode] = {"fit": schema, "validation": val, "test": test,
                             "recommended_approach": winner, "selection_metric": f"validation NDCG@{selection}"}
            metric_plot({key: test["approaches"][key] for key in APPROACHES},
                        path / f"{mode}_comparison.png", f"Test ranking of {mode} candidates",
                        k=config["selection_k"])
            if config["ablation"]:
                metric_plot({key: test["approaches"][key] for key in estimators},
                            path / f"{mode}_ablation.png", f"Test {mode} feature ablation",
                            k=config["selection_k"])
            importance_plot(models[mode], path / f"{mode}_feature_importance.png")
        examples = cross_dataset(engine, models)
    write_json(path / "hybrid_metrics.json", results)
    write_json(path / "cross_dataset_examples.json", examples)
    write_json(path / "ranking_config.json", config)
    state["metrics"] = results
    return results, examples
