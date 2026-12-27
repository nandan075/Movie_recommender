"""Run isolated content retrieval and compare with the lexical baseline."""
import pandas as pd

from src.artifacts import SPLITS, read_json, write_json
from src.evaluation.plots import metric_plot, movie_record
from src.evaluation.protocol import Query, available, historical_queries, report_rankings, timed_rank
from src.models.content import build_content


def run_content(processed, path, state, config, encoder=None):
    catalogue = pd.read_parquet(processed / "catalogue.parquet")
    cutoff = read_json(processed / "preprocessing_report.json")["windows"]["base_train"]["last"]
    content = build_content(catalogue, path, config, state["identity"], available(catalogue), cutoff, encoder)
    queries = historical_queries(processed, SPLITS[:3], "test", "movie", catalogue, config)
    reports = {}
    for name, method in (("sentence_bert", content.semantic_candidates), ("tfidf", content.lexical_candidates)):
        results, times = timed_rank(queries, lambda query: method(query, max(config["ks"])), name)
        reports[name] = report_rankings(queries, results, catalogue, config, times=times,
                                       cold_items=~catalogue.has_base_cf.to_numpy())
    examples = {}
    for lang in ("te", "hi", "ta", "ml", "kn", "bn", "mr", "en", "ja", "ko", "fr"):
        choices = catalogue.loc[catalogue.original_language.eq(lang) & catalogue.has_overview, "movie_id"]
        if choices.empty:
            continue
        movie = int(choices.iloc[0])
        examples[lang] = {"query": movie_record(catalogue, movie),
                          "recommendations": [movie_record(catalogue, item) for item in
                                              content.semantic_candidates(Query(movie, (movie,)), 5)]}
    write_json(path / "content_metrics.json", reports)
    write_json(path / "multilingual_examples.json", examples)
    metric_plot(reports, path / "content_comparison.png", "Content retrieval on historical movie queries",
                k=min(config["ks"], key=lambda k: abs(k - 10)))
    state["metrics"] = reports
    return reports, examples
