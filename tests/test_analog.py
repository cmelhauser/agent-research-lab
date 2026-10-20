"""The analog agents: windows, the causal library, predictions, legs and the report."""

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import analog, classical, portfolio

SMALL = analog.Spec(window=6, horizon=2, neighbours=3, min_library=20)


def waves(n=400, period=9, seed=0):
    rng = np.random.default_rng(seed)
    return np.sin(2 * np.pi * np.arange(n) / period) * 0.01 + rng.normal(0, 0.0005, n)


def hourly_frame(days, seed, start="2018-01-01"):
    rng = np.random.default_rng(seed)
    hours = pd.date_range(start, periods=days * 24, freq="h", tz="UTC")
    close = 100 * np.exp(np.cumsum(rng.normal(0.0001, 0.004, len(hours))))
    return pd.DataFrame({EVENT_TIME: hours, AVAILABLE_AT: hours + pd.Timedelta(hours=1), "close": close})


def test_windows_drop_missing_and_flat_windows_and_standardise_the_shape():
    returns = np.concatenate([[np.nan], waves(60), np.zeros(10)])
    features, target, ends = analog.windows(returns, SMALL)
    assert features.shape[1] == SMALL.window
    assert np.allclose(features.std(axis=1, ddof=1), 1.0)
    assert ends.min() == SMALL.window  # the first window starts after the missing first return
    assert ends.max() == 60 + SMALL.window - 1  # windows lying wholly in the flat tail have no spread
    assert not np.isnan(target).any()
    _, open_target, _ = analog.windows(np.concatenate([[np.nan], waves(60)]), SMALL)
    assert np.isnan(open_target[-SMALL.horizon :]).all()  # the last windows have no known forward return
    assert not np.isnan(open_target[: -SMALL.horizon]).any()


def test_a_periodic_series_is_predicted_by_its_own_past_cycles():
    returns = np.concatenate([[np.nan], waves(400)])
    queries = np.arange(150, 380)
    guess = analog.predictions(returns, queries, SMALL)
    actual = np.array([returns[i + 1 : i + 3].sum() for i in queries])
    assert np.mean(np.sign(guess) == np.sign(actual)) > 0.8


def test_the_library_never_uses_the_future():
    returns = np.concatenate([[np.nan], waves(300, seed=1)])
    queries = np.arange(100, 200)
    full = analog.predictions(returns, queries, SMALL)
    cut = analog.predictions(returns[:201], queries, SMALL)  # the data ends at the last query
    np.testing.assert_allclose(full, cut)
    rewritten = returns.copy()
    rewritten[201:] = np.random.default_rng(5).normal(0, 0.05, len(rewritten) - 201)
    np.testing.assert_allclose(full, analog.predictions(rewritten, queries, SMALL))


def test_a_small_library_or_an_unusable_query_gives_no_prediction():
    returns = np.concatenate([[np.nan], waves(120)])
    guess = analog.predictions(returns, np.array([0, 5, 20, 100]), SMALL)
    assert np.isnan(guess[:2]).all()  # no window ends there
    assert np.isnan(guess[2])  # fewer than min_library windows are known yet
    assert not np.isnan(guess[3])
    assert analog.predictions(returns, np.array([], dtype=int), SMALL).size == 0
    assert np.isnan(analog.predictions(returns, np.array([0, 3]), SMALL)).all()  # no usable query


def test_daily_prediction_is_causal_on_bars(monkeypatch):
    monkeypatch.setattr(analog, "DAILY_SPEC", SMALL)
    bars = prices(300, seed=3)
    full = analog.daily_prediction(bars)
    cut = analog.daily_prediction(bars.iloc[:200].reset_index(drop=True))
    pd.testing.assert_series_equal(full.iloc[:200], cut, check_names=False)
    assert full.iloc[:20].isna().all()
    assert full.iloc[-1] == full.iloc[-1]


def test_hourly_prediction_waits_for_hours_before_the_daily_close(monkeypatch):
    monkeypatch.setattr(analog, "HOURLY_SPEC", analog.Spec(12, 4, 5, 200))
    bars = prices(60, seed=3)
    hours = hourly_frame(60, seed=4)
    guess = analog.hourly_prediction(bars, hours)
    assert guess.notna().sum() > 30
    assert guess.iloc[:5].isna().all()  # too little history early on
    stale = hours[hours[EVENT_TIME] < pd.Timestamp("2018-02-10", tz="UTC")]
    short = analog.hourly_prediction(bars, stale)
    assert short.iloc[-1] != short.iloc[-1]  # no recent hours: no prediction


def test_the_leg_is_long_only_while_the_prediction_is_positive():
    bars = prices(200, seed=2)
    up = analog.analog_leg(bars, pd.Series(1.0, index=bars.index), analog.COSTS)
    flat = analog.analog_leg(bars, pd.Series(-1.0, index=bars.index), analog.COSTS)
    assert up.held.max() > 0
    assert flat.held.abs().sum() == 0


def world(days=1500):
    daily = {"BTC-USD": prices(days, seed=1), "ETH-USD": prices(days, seed=2)}
    hourly = {"BTC-USD": hourly_frame(days, 3), "ETH-USD": hourly_frame(days, 4)}
    return daily, hourly


def test_legs_share_dates_from_the_start(monkeypatch):
    monkeypatch.setattr(analog, "DAILY_SPEC", SMALL)
    monkeypatch.setattr(analog, "HOURLY_SPEC", analog.Spec(12, 4, 5, 200))
    daily, hourly = world(1300)
    legs = analog.build_legs(daily, hourly)
    assert list(legs) == [portfolio.CANDIDATE, *analog.AGENTS]
    index = legs[portfolio.CANDIDATE].returns.index
    assert index.min() >= analog.START
    assert all(leg.returns.index.equals(index) for leg in legs.values())


def test_report_end_to_end(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(analog, "DAILY_SPEC", SMALL)
    monkeypatch.setattr(analog, "HOURLY_SPEC", analog.Spec(12, 4, 5, 200))
    daily, hourly = world(1300)
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, daily["BTC-USD"], [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, daily["ETH-USD"], [EVENT_TIME])
    for coin, dataset in analog.HOURLY.items():
        store.write(dataset, hourly[coin], [EVENT_TIME])
    out = tmp_path / "a.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "analog", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "# Analog study" in text
    assert "DSR at 72 trials" in text
    assert "the two analog agents mixed" in text
