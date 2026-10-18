"""The time-series study: Kalman slope, Markov-switching probability, Hurst, lead-lag and the report."""

import argparse
import itertools

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_moments import bars as make_bars
from test_moments import frames as make_frames

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.research import classical, moments, portfolio, timeseries


def trend_series(n=700, drift=0.003, seed=0):
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(drift + rng.normal(0, 0.01, n))))


def test_refit_starts_begin_after_the_minimum_history():
    starts = list(timeseries.refit_starts(1000))
    assert starts[0] == timeseries.STATE_MIN
    assert all(b - a == timeseries.STATE_EVERY for a, b in itertools.pairwise(starts))


def test_kalman_slope_follows_the_trend_and_does_not_look_ahead():
    close = trend_series()
    slope = timeseries.kalman_slope(close)
    assert slope.iloc[: timeseries.STATE_MIN].isna().all()
    assert slope.iloc[timeseries.STATE_MIN :].mean() > 0
    cut = 640
    part = timeseries.kalman_slope(close.iloc[:cut])
    assert np.allclose(slope.iloc[:cut].to_numpy(), part.to_numpy(), equal_nan=True)


def test_markov_probability_is_higher_in_a_turbulent_stretch_and_does_not_look_ahead():
    rng = np.random.default_rng(1)
    day = np.arange(900)
    vol = np.where(((day > 100) & (day < 200)) | ((day > 600) & (day < 700)), 0.08, 0.01)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, vol))))
    prob = timeseries.markov_high_probability(close)
    assert prob.iloc[: timeseries.STATE_MIN].isna().all()
    assert prob.dropna().between(-1e-9, 1 + 1e-9).all()
    assert prob.iloc[610:700].mean() > 0.9
    assert prob.iloc[710:800].mean() < 0.1
    part = timeseries.markov_high_probability(close.iloc[:640])
    assert np.allclose(prob.iloc[:640].to_numpy(), part.to_numpy(), equal_nan=True)


def test_a_failed_fit_keeps_the_old_parameters_or_leaves_the_model_missing(monkeypatch):
    close = trend_series()

    class Failing:  # pylint: disable=too-few-public-methods
        """A model whose construction always fails."""

        def __init__(self, *args, **kwargs):
            raise ValueError("no fit")

    monkeypatch.setattr(timeseries, "UnobservedComponents", Failing)
    assert timeseries.kalman_slope(close).isna().all()
    monkeypatch.setattr(timeseries, "MarkovRegression", Failing)
    assert timeseries.markov_high_probability(close).isna().all()


def test_a_later_failed_fit_keeps_the_previous_parameters(monkeypatch):
    close = trend_series(900)
    real = timeseries.UnobservedComponents
    calls = {"n": 0}

    class Flaky:
        """A model that fits on short series, fails to fit on longer ones, and always filters."""

        def __init__(self, y, **kwargs):
            self.model = real(y, **kwargs)
            self.long = len(y) > 600
            self.is_fit = len(y) < 900

        def fit(self, **kwargs):
            calls["n"] += 1
            if self.is_fit and self.long:
                raise ValueError("second fit fails")
            return self.model.fit(**kwargs)

        def filter(self, params):
            return self.model.filter(params)

    monkeypatch.setattr(timeseries, "UnobservedComponents", Flaky)
    slope = timeseries.kalman_slope(close)
    assert slope.iloc[timeseries.STATE_MIN + 100 :].notna().all()  # the first parameters were reused


def test_hurst_separates_trending_random_and_mean_reverting_paths():
    rng = np.random.default_rng(2)
    n = 3000
    random_walk = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, n))))
    steps = np.zeros(n)
    noise = rng.normal(0, 0.01, n)
    for i in range(1, n):
        steps[i] = 0.5 * steps[i - 1] + noise[i]
    trending = pd.Series(100 * np.exp(np.cumsum(steps)))
    reverting = pd.Series(100 * np.exp(0.1 * np.sin(np.arange(n) / 3.0) + rng.normal(0, 0.003, n)))

    def last_hurst(close):
        return float(timeseries.hurst(close).iloc[-1])

    assert last_hurst(trending) > last_hurst(random_walk) > last_hurst(reverting)
    assert timeseries.hurst(random_walk).iloc[: timeseries.HURST_WINDOW - 1].isna().all()


def test_lead_lag_forecasts_use_the_other_asset_and_do_not_look_ahead():
    rng = np.random.default_rng(3)
    n = 800
    btc_r = rng.normal(0, 0.02, n)
    eth_r = np.concatenate(([0.0], 0.5 * btc_r[:-1])) + rng.normal(0, 0.005, n)  # ETH follows yesterday's BTC
    index = pd.date_range("2018-01-01", periods=n, freq="D", tz="UTC")
    closes = pd.DataFrame(
        {"BTC-USD": 100 * np.exp(np.cumsum(btc_r)), "ETH-USD": 100 * np.exp(np.cumsum(eth_r))}, index=index
    )
    forecasts = timeseries.lead_lag_forecasts(closes)
    assert set(forecasts) == {"BTC-USD", "ETH-USD"}
    valid = forecasts["ETH-USD"].dropna()
    actual = np.log(closes["ETH-USD"]).diff().shift(-1).reindex(valid.index)
    assert np.corrcoef(valid.iloc[:-1], actual.iloc[:-1])[0, 1] > 0.3
    part = timeseries.lead_lag_forecasts(closes.iloc[:500])
    assert np.allclose(forecasts["ETH-USD"].iloc[:500].to_numpy(), part["ETH-USD"].to_numpy(), equal_nan=True)


def test_variants_produce_bounded_positions_and_returns_share_dates():
    frames = {k: v for k, v in make_frames(900).items() if k in moments.ASSETS}
    inputs = timeseries.prepare(frames)
    for variant in (portfolio.CANDIDATE, *timeseries.VARIANTS):
        for asset in moments.ASSETS:
            position = timeseries.RULES[variant](inputs.bars[asset], inputs)
            assert position.dropna().between(0.0, 1.0).all(), (variant, asset)
    start = max(f[EVENT_TIME].min() for f in frames.values())
    returns = moments.variant_returns(inputs, start, rules=timeseries.RULES, names=timeseries.VARIANTS)
    assert list(returns.columns) == [portfolio.CANDIDATE, *timeseries.VARIANTS]
    assert len(returns) == len(returns.dropna())
    own = pd.Series([1.0, 2.0, 3.0])
    assert timeseries.candidate_where_missing(pd.Series([np.nan, 1.0, 1.0]), own, own * 10).tolist() == [
        10.0,
        2.0,
        3.0,
    ]


def test_context_rows_cover_every_test():
    rng = np.random.default_rng(4)
    index = pd.date_range("2018-01-01", periods=800, freq="D", tz="UTC")
    closes = pd.DataFrame(
        {k: 100 * np.exp(np.cumsum(rng.normal(0, 0.02, 800))) for k in moments.ASSETS}, index=index
    )
    rows = timeseries.context_rows(closes)
    assert len(rows) == 2 * 4 + 2
    assert all(0.0 <= r[2] <= 1.0 or "Hurst" in r[1] for r in rows)


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    frames = make_frames(900)
    store.write(classical.DAILY, frames["BTC-USD"], [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, frames["ETH-USD"], [EVENT_TIME])
    out = tmp_path / "t.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "timeseries", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("## Headline numbers", "## Against the candidate", "## Diagnostic", "## Context: serial"):
        assert heading in text
    assert timeseries.timeseries_report(store, argparse.Namespace()).startswith("# Time-series study")
    assert make_bars(10).shape[0] == 10
    assert prices(5).shape[0] == 5


def test_dispatch_refuses_a_copy_of_a_prepared_frame():
    frames = {k: v for k, v in make_frames(900).items() if k in moments.ASSETS}
    inputs = timeseries.prepare(frames)
    with pytest.raises(LabError, match="copy"):
        timeseries.dispatch(inputs.bars["BTC-USD"].copy(), inputs, portfolio.CANDIDATE)
