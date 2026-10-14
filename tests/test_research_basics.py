"""Research building blocks: split, report, statistics and signals."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from fakes import random_bars

from lab.data.store import AVAILABLE_AT, EVENT_TIME
from lab.features.ict import ict_features
from lab.research import report, signals, split, stats


def test_training_cuts_on_availability():
    times = pd.to_datetime(["2024-12-31 22:00", "2024-12-31 23:00", "2025-01-01 00:00"], utc=True)
    frame = pd.DataFrame({EVENT_TIME: times, AVAILABLE_AT: times + pd.Timedelta(hours=1)})
    kept = split.training(frame)
    # The 23:00 bar closes exactly at the boundary and is known; the 00:00 bar is holdout.
    assert len(kept) == 2
    assert kept.index.tolist() == [0, 1]


def test_markdown_table_and_cells():
    assert report.cell(float("nan")) == "n/a"
    assert report.cell(0.123456) == "0.1235"
    assert report.cell("x") == "x"
    table = report.markdown_table(["a", "b"], [[1, 2.5], ["z", float("nan")]])
    assert table.splitlines() == ["| a | b |", "|---|---|", "| 1 | 2.5 |", "| z | n/a |"]


def test_stationarity_separates_noise_from_random_walk():
    rng = np.random.default_rng(0)
    noise = pd.Series(rng.normal(size=1500))
    walk = noise.cumsum()
    assert stats.stationarity(noise).verdict == "stationary"
    assert stats.stationarity(walk).verdict == "unit root"


def test_stationarity_inconclusive_branch(monkeypatch):
    monkeypatch.setattr(stats, "adfuller", lambda *_a, **_k: SimpleNamespace(pvalue=0.5))
    monkeypatch.setattr(stats, "kpss", lambda *_a, **_k: (0, 0.5))
    assert stats.stationarity(pd.Series(range(20))).verdict == "inconclusive"


def test_information_coefficient_detects_and_rejects():
    rng = np.random.default_rng(1)
    signal = pd.Series(rng.normal(size=2000))
    forward = signal * 0.5 + pd.Series(rng.normal(size=2000))
    strong = stats.information_coefficient(signal, forward, horizon=1)
    assert strong.ic > 0.3
    assert strong.p_value < 1e-6
    noise = stats.information_coefficient(signal, pd.Series(rng.normal(size=2000)), horizon=1)
    assert noise.p_value > 0.01
    # Overlapping horizons shrink the effective sample, so the same IC is less significant.
    assert stats.information_coefficient(signal, forward, horizon=12).p_value > strong.p_value


def test_information_coefficient_degenerate_inputs():
    flat = pd.Series([0.0] * 10)
    moving = pd.Series(np.arange(10.0))
    assert stats.information_coefficient(flat, moving, 1) == (0.0, 10, 0.0, 1.0)
    assert stats.information_coefficient(moving, flat, 1).p_value == 1.0
    assert stats.information_coefficient(pd.Series([1.0, 2.0]), pd.Series([1.0, 2.0]), 1).n == 2


def test_directional_edge():
    signal = pd.Series([1, -1, 0, 1, np.nan])
    forward = pd.Series([0.01, -0.02, 0.5, -0.005, 0.1])
    edge = stats.directional_edge(signal, forward)
    assert edge.events == 3
    assert edge.mean_bps == pytest.approx((100 + 200 - 50) / 3)
    assert edge.hit_rate == pytest.approx(2 / 3)
    assert stats.directional_edge(pd.Series([0, 0]), pd.Series([0.1, 0.2])) == (0, 0.0, 0.0)


def test_benjamini_hochberg():
    q = stats.benjamini_hochberg([0.01, 0.04, 0.03, 0.9])
    assert q == pytest.approx([0.04, 0.0533333, 0.0533333, 0.9], rel=1e-4)
    assert stats.benjamini_hochberg([0.5]) == [0.5]
    assert max(stats.benjamini_hochberg([0.9, 0.99])) <= 1.0


def test_direction_signals_are_bounded_and_aligned():
    bars = random_bars(600)
    out = signals.direction_signals(ict_features(bars), bars["close"])
    assert len(out) == len(bars)
    assert out.isin([-1, 0, 1]).all().all()
    assert out["bos"].ne(0).any()
