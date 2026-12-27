"""Run matrix factorization fitting and held-out evaluation."""
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from src.artifacts import SPLITS, write_json
from src.data.preprocess import validate_catalogue
from src.evaluation.plots import loss_plot, metric_plot
from src.evaluation.protocol import available, historical_queries, report_rankings, timed_rank
from src.models.factorization import Factors, fit_mf


def run_mf(processed, path, state, config):
    catalogue = pd.read_parquet(processed / "catalogue.parquet")
    validate_catalogue(catalogue)
    train = pd.read_parquet(processed / "base_train.parquet")
    dev = pd.read_parquet(processed / "base_dev.parquet")
    history, fit = fit_mf(train, dev, path, config, state["identity"])
    del train, dev
    factors = Factors(path, available(catalogue))
    ratings = factors.rating_errors(pd.read_parquet(processed / "test.parquet"))
    queries = historical_queries(processed, SPLITS[:3], "test", "personal", catalogue, config)
    k = max(config["ks"])

    def recommend(query, baseline=False):
        ids = factors.candidates(query, k, baseline=baseline, min_history=config["min_history"])
        if len(ids) < k:
            tail = factors.popularity(query, 2 * k)
            ids = np.r_[ids, tail[~np.isin(tail, ids)][:k - len(ids)]]
        return ids

    reports = {}
    with threadpool_limits(limits=config["threads"], user_api="blas"):
        for name, method in (("matrix_factorization", recommend),
                             ("rating_bias", lambda query: recommend(query, True)),
                             ("popularity", lambda query: factors.popularity(query, k))):
            ranked, times = timed_rank(queries, method, name)
            if any(np.intersect1d(query.seen, ids).size for query, ids in zip(queries, ranked)):
                raise ValueError("MF recommendations contain watched movies.")
            reports[name] = report_rankings(queries, ranked, catalogue, config, times=times,
                                            cold_items=factors.movie_rows < 0, cold_users=factors.user_rows)
    metrics = {"fit": fit, "rating_error": ratings, "personal_ranking": reports}
    write_json(path / "mf_metrics.json", metrics)
    loss_plot(history, path / "training_curves.png")
    metric_plot(reports, path / "mf_comparison.png", "Personalized retrieval on historical users",
                k=min(config["ks"], key=lambda k: abs(k - 10)))
    state["metrics"] = metrics
    return metrics
