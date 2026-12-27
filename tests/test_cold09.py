"""Label-independent scoring, query-level uncertainty and safe selection."""

from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from src.evaluation.audit09 import simulate
from src.evaluation.metrics09 import paired
from src.evaluation.protocol import top_ids
from src.evaluation.report09 import select
from src.inference.cold09 import BASE, FIELDS, Policy, blend, normalize, shortlist, union


def test_observed_only_weights_and_deduplication():
    assert np.allclose(normalize([5, 10, 15, np.nan]), [0, 0.5, 1, np.nan], equal_nan=True)
    assert np.allclose(normalize([4, 4]), [0.5, 0.5])
    got = blend([[0.9, 0.7, np.nan], [np.nan, 0.5, np.nan]], [1, 2])
    assert np.allclose(got, [0.9, 1.7 / 3, np.nan], equal_nan=True)
    assert union([4, 3, 4, 7], [3, 5, 6, 6]).tolist() == [4, 3, 7, 5, 6]


@pytest.mark.parametrize("method", ["protected", "separate", "adaptive", "rank", "normalized"])
def test_shortlist_cold_and_warm(method):
    cold = np.array([False, True, False, True, False])
    ids = np.arange(5)
    first = np.array([1, 0.2, 0.8, 0.1, 0.9])
    sim = np.array([0.8, 1, 0.1, 0.3, 0.2])
    p = Policy("test", method, 3, 1)
    selected = shortlist(ids, first, sim, cold, p, top_ids, False)
    assert 1 in selected and len(set(selected)) == 3 and 0 in selected
    assert np.array_equal(selected, shortlist(ids, first, sim, cold, p, top_ids, False))
    assert 1 not in shortlist(ids, first, sim, cold, replace(p, method="original"), top_ids, False)
    assert len(shortlist(ids, first, sim, ~np.ones(5, bool), p, top_ids, True)) == 3


def test_missing_cf_simulation_does_not_change_model_features():
    original = np.ones((2, len(FIELDS)))
    simulated = simulate(original, np.array([0.7, 0.5]))
    assert np.all(original == 1)
    for name in ("cf", "rating"):
        assert np.isnan(simulated[:, FIELDS.index(name)]).all()
    for name in ("cold", "missing_cf", "missing_rating"):
        assert simulated[:, FIELDS.index(name)].all()
    assert not simulated[:, FIELDS.index("has_factor")].any()
    assert simulated[:, FIELDS.index("calibrated")].tolist() == [0.7, 0.5]


def test_bootstrap_includes_missed_targets_and_respects_pairs():
    df = pd.DataFrame(
        dict(
            query_key=[1, 2],
            ndcg10=[0.5, 0.5],
            candidate_recall=[1.0, 0.1],
            shortlist_recall=[0.5, 0.1],
            short_cold_hits=[0, 0],
            top10_cold_hits=[0, 0],
            cold_targets=[2, 8],
        )
    )
    cfg = dict(seed=42, bootstrap_draws=100)
    out = paired(df.assign(top10_cold_hits=[1, 0]), df, cfg)
    assert out["cold_top10_recall"]["delta"] == 0.1
    assert out["cold_top10_recall"]["ci95"][0] == 0
    empty = df.assign(cold_targets=0)
    assert paired(empty, empty, cfg)["cold_top10_recall"]["ci95"] is None
    with pytest.raises(ValueError, match="Unpaired"):
        paired(df.iloc[::-1], df, cfg)


def test_review_gate_rejects_slow_uncertain_or_smoke_winner():
    cfg = dict(bootstrap_draws=100, smoke=False, target_ms=30)
    quality = {"ndcg10": 0.2}
    gains = dict(ci95=[0.001, 0.02], valid_draws=100)
    test = dict(
        **quality,
        latency_ms=dict(p95_ms=29),
        functional=True,
        paired=dict(
            ndcg10=dict(ci95=[0.0, 0.0]), cold_top10_recall=gains, cold_shortlist_recall=gains
        ),
    )
    values = {BASE: quality, "policy": test}
    assert select("movie", values, cfg) == "policy"
    assert select("movie", values, {**cfg, "smoke": True}) == BASE
    test["latency_ms"]["p95_ms"] = 30
    assert select("movie", values, cfg) == BASE
    test["latency_ms"]["p95_ms"] = 20
    test["ndcg10"] = 0.199
    assert select("personal", values, cfg) == BASE
    gains["ci95"][0] = 0
    assert select("movie", values, cfg) == BASE
