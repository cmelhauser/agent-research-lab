"""The complementarity harness: daily returns, the gate with and without the agent, and the metrics."""

import math

import numpy as np
import pandas as pd
import pytest
from fakes import random_bars
from test_classical import prices
from test_gate import agents

from lab.backtest import complement
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, gate

STRATEGY = """
import pandas as pd


def positions(bars):
    close = bars["close"]
    return (close > close.rolling(50).mean()).astype(float) * 1.5 - 0.2
"""


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2021-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 60)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    built = Store(tmp_path_factory.mktemp("complement") / "data")
    built.write(
        "binance/spot/klines/BTCUSDT/1h", random_bars(24 * 900, start="2022-01-01T00:00Z"), [EVENT_TIME]
    )
    built.write(classical.DAILY, prices(2600, seed=4), [EVENT_TIME])
    return built


def agent(tmp_path):
    folder = tmp_path / "agent"
    (folder / "tools").mkdir(parents=True, exist_ok=True)
    (folder / "tools" / "strategy.py").write_text(STRATEGY, encoding="utf-8")
    return folder


def test_daily_returns_compound_the_four_hour_bars_and_count_position_changes():
    index = pd.date_range("2026-01-01", periods=12, freq="4h", tz="UTC")
    bars = pd.DataFrame(
        {EVENT_TIME: index, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0 * 1.01 ** np.arange(12)}
    )
    position = pd.Series([0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 1, 1], dtype=float)
    daily, changes = complement.daily_returns(bars, position)
    assert len(daily) == 2
    assert changes == 3
    assert daily.iloc[0] > 0


def test_finite_zeroes_undefined_metrics():
    assert complement.finite(float("nan")) == 0.0
    assert complement.finite(math.inf) == 0.0
    assert complement.finite(1.5) == 1.5


def test_standing_reports_correlation_and_needs_enough_downtrend_days(store):
    pool = agents(2600)
    pool.index = pd.date_range("2018-06-01", periods=2600, freq="D", tz="UTC")
    mine = pool["alpha"] * 0.5 + 0.0001
    withheld = pool.assign(candidate=mine)
    correlation, down = complement.standing(store, withheld)
    assert 0.0 < correlation <= 1.0
    assert math.isfinite(down)
    short = withheld[withheld.index < pd.Timestamp("2023-01-20", tz="UTC")]
    assert complement.standing(store, short)[1] == 0.0  # too few validation days in a downtrend


def test_mixing_in_the_same_series_changes_nothing_and_a_better_one_helps():
    index = pd.date_range("2023-01-01", periods=300, freq="D", tz="UTC")
    rng = np.random.default_rng(1)
    base = pd.Series(rng.normal(0.0004, 0.005, 300), index=index)
    same, same_dd = complement.mixed_change(base, base)
    assert same == pytest.approx(0.0, abs=1e-9)
    assert same_dd == pytest.approx(0.0, abs=1e-9)
    better, _ = complement.mixed_change(base, base + 0.002)
    assert better > 0
    mean_sharpe, _ = complement.mean_change([base, base * 2], base + 0.002)
    assert mean_sharpe > 0


def test_a_noise_agent_stays_inside_the_placebo_floor_for_every_seed():
    """The old gate re-run moved the Sharpe by -0.10 to +0.42 for pure noise; this mix must not."""
    index = pd.date_range("2023-01-01", periods=500, freq="D", tz="UTC")
    rng = np.random.default_rng(2)
    bases = [
        pd.Series(rng.normal(0.0004, 0.005, 500), index=index),
        pd.Series(rng.normal(0.0003, 0.008, 500), index=index),
    ]
    floor = complement.placebo_floor(bases, 0.01)
    assert -0.2 < floor < 0.2  # the old gate re-run swung by -0.10 to +0.42 for pure noise
    assert -0.2 < floor < 0.2  # the old gate re-run swung by -0.10 to +0.42 for pure noise
    for seed in range(8):
        noise = pd.Series(np.random.default_rng(100 + seed).normal(0.0, 0.01, 500), index=index)
        assert abs(complement.mean_change(bases, noise)[0]) < 0.15
    zero = complement.mean_change(bases, pd.Series(0.0, index=index))[0]
    assert abs(zero) < 0.1  # a zero-return agent used to score +0.21


def test_the_metrics_cover_every_criterion_and_clip_negative_targets(tmp_path, store, monkeypatch):
    pool = agents(2600)
    pool.index = pd.date_range("2018-06-01", periods=2600, freq="D", tz="UTC")
    monkeypatch.setattr(complement, "agent_returns", lambda _store: pool)
    monkeypatch.setattr(complement.dev, "data_dir", lambda: store.root)
    metrics = complement.evaluate(agent(tmp_path), store)
    assert set(metrics) == {
        "complement_score",
        "delta_sharpe",
        "delta_drawdown",
        "placebo_floor",
        "max_corr",
        "own_sharpe",
        "down_trend_sharpe",
        "exposure",
        "trades",
    }
    assert all(math.isfinite(v) for v in metrics.values())
    assert 0.0 <= metrics["exposure"] <= 1.0  # the -0.2 targets were clipped to flat
    assert metrics["trades"] > 0
    penalty = 0.5 * max(0.0, metrics["max_corr"] - 0.6)
    expected = metrics["delta_sharpe"] + 0.5 * metrics["delta_drawdown"] - penalty - metrics["placebo_floor"]
    assert metrics["complement_score"] == pytest.approx(expected)
    default = complement.evaluate(agent(tmp_path), None)
    assert default["trades"] == metrics["trades"]
