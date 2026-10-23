"""Romano-Wolf stepdown: noise survives nowhere, an edge does, p-values are ordered, the report runs."""

import numpy as np
import pandas as pd
import pytest

from lab.data.store import EVENT_TIME, Store
from lab.research import multiple_testing as mt
from lab.research.multiple_testing import romano_wolf


def frame(columns, days=800, seed=1):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({name: rng.normal(drift, 0.01, days) for name, drift in columns.items()})


def test_pure_noise_has_no_survivors_at_five_percent_across_many_seeds():
    rejected = 0
    for seed in range(8):
        table = romano_wolf(frame({f"n{i}": 0.0 for i in range(15)}, seed=seed), resamples=300)
        rejected += int((table["p_adjusted"] < 0.05).any())
    assert rejected <= 1  # the family-wise error is 5% per trial of the whole pool


def test_a_real_edge_survives_among_noise_and_noise_does_not():
    columns = {"edge": 0.002, **{f"n{i}": 0.0 for i in range(9)}}
    table = romano_wolf(frame(columns), resamples=400)
    assert table.loc["edge", "p_adjusted"] < 0.05
    assert (table.drop(index="edge")["p_adjusted"] > 0.05).all()
    assert table.loc["edge", "t"] == table["t"].max()


def test_adjusted_p_values_never_fall_below_the_raw_ones_and_do_not_fall_down_the_ranking():
    table = romano_wolf(frame({f"a{i}": 0.0004 * i for i in range(8)}), resamples=400)
    assert (table["p_adjusted"] >= table["p_raw"] - 1e-12).all()
    ranked = table.sort_values("t", ascending=False)["p_adjusted"].to_numpy()
    assert (np.diff(ranked) >= -1e-12).all()
    assert ((table["p_adjusted"] >= 0) & (table["p_adjusted"] <= 1)).all()


def test_a_column_with_no_spread_gets_a_zero_statistic_and_the_result_is_repeatable():
    data = frame({"a": 0.001, "b": 0.0})
    data["flat"] = 0.01
    first = romano_wolf(data, resamples=200)
    assert first.loc["flat", "t"] == 0.0
    assert first.equals(romano_wolf(data, resamples=200))
    assert first.loc["a", "mean"] == pytest.approx(data["a"].mean())


def test_block_resamples_have_the_original_length_and_stay_in_range():
    rng = np.random.default_rng(0)
    for n in (50, 53, 400):
        idx = mt.block_indices(n, rng)
        assert len(idx) == n
        assert idx.min() >= 0
        assert idx.max() < n


def test_the_report_names_survivors_against_zero_and_against_the_mix(monkeypatch):
    pool = frame({"edge": 0.003, "a": 0.0, "b": 0.0, "c": 0.0}, days=600)
    pool.index = pd.date_range("2020-01-01", periods=600, tz="UTC")
    monkeypatch.setattr(mt, "agent_returns", lambda _store: pool)
    monkeypatch.setattr(mt, "RESAMPLES", 300)
    monkeypatch.setattr(
        mt, "romano_wolf", lambda data, resamples=300, seed=mt.SEED: romano_wolf(data, resamples, seed)
    )
    text = mt.romano_wolf_report(Store.__new__(Store), None)
    assert "## Against zero" in text
    assert "## Against the equal mix" in text
    assert "of 4 agents survive" in text
    assert "| edge |" in text
    assert EVENT_TIME not in text
