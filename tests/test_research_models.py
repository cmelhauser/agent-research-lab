"""Leads/lags panel, GARCH regimes and ARIMA skill on synthetic data."""

import numpy as np
import pandas as pd
import pytest

from lab.research import forecast, leads, regime


def test_transform():
    level = pd.Series([1.0, 2.0, 4.0])
    assert leads.transform(level, "diff").tolist()[1:] == [1.0, 2.0]
    assert leads.transform(level, "logdiff").iloc[1] == pytest.approx(np.log(2))


def test_panel_is_point_in_time(research_store):
    store = research_store
    panel = leads.daily_panel(store)
    assert list(panel.columns) == ["btc", *leads.FRED_SERIES, "stablecoins"]
    assert not panel.isna().any().any()
    assert panel.index.is_monotonic_increasing
    # The macro change on a decision day is the one that was published a day earlier.
    levels = store.read("fred/DTWEXBGS")["value"].to_numpy()
    first = panel.index[0]
    published = levels[: (first - pd.Timestamp("2023-01-01", tz="UTC")).days - 1]
    assert panel["dollar"].iloc[0] == pytest.approx(np.log(published[-1] / published[-2]))


def test_lead_table_finds_the_planted_lead(research_store):
    store = research_store
    panel = leads.daily_panel(store)
    table = leads.lead_table(panel)
    assert table["cause"].tolist() == [*leads.FRED_SERIES, "stablecoins"]
    dollar = table[table["cause"] == "dollar"].iloc[0]
    assert dollar["q"] < 0.001
    assert (table[table["cause"] != "dollar"]["q"] > 0.01).all()
    lags, p = leads.joint_lead(panel)
    assert p < 0.001
    assert lags >= 1


def test_lead_pvalue_ignores_pure_noise():
    rng = np.random.default_rng(11)
    panel = pd.DataFrame({"btc": rng.normal(size=800), "noise": rng.normal(size=800)})
    assert leads.lead_pvalue(panel, ["noise"], 3) > 0.01


def garch_returns(n=900, seed=5, omega=0.05, alpha=0.1, beta=0.85):
    rng = np.random.default_rng(seed)
    variance, out = omega / (1 - alpha - beta), np.empty(n)
    for t in range(n):
        out[t] = rng.normal() * np.sqrt(variance)
        variance = omega + alpha * out[t] ** 2 + beta * variance
    return pd.Series(out / 100, index=pd.date_range("2021-01-01", periods=n, freq="D"))


def test_fit_garch_recovers_persistence():
    params = regime.fit_garch(garch_returns(3000).to_numpy() * 100)
    assert 0.7 < params.alpha + params.beta < 1.0


def test_variance_recursion_matches_hand_calculation():
    params = regime.GarchParams(0.1, 0.2, 0.5)
    out = regime.variance_forecasts(np.array([1.0, 2.0]), params, 1.0)
    assert out.tolist() == pytest.approx([0.1 + 0.2 + 0.5, 0.1 + 0.2 * 4 + 0.5 * 0.8])


def test_garch_variance_is_causal():
    r = garch_returns()
    full = regime.garch_variance(r, min_obs=300, refit_every=100)
    assert full.iloc[:299].isna().all()
    assert full.iloc[299:].notna().all()
    for cut in (350, 500, 700):
        part = regime.garch_variance(r.iloc[:cut], min_obs=300, refit_every=100)
        pd.testing.assert_series_equal(part, full.iloc[:cut])
    future = r.copy()
    future.iloc[600:] *= 5
    pd.testing.assert_series_equal(
        regime.garch_variance(future, min_obs=300, refit_every=100).iloc[:600], full.iloc[:600]
    )


def test_regimes_rank_volatility():
    r = garch_returns(1500)
    variance = regime.garch_variance(r, min_obs=300, refit_every=100)
    flags = regime.high_vol_flags(variance, quantile=0.8, min_periods=100)
    assert not flags.iloc[:299].any()
    report = regime.regime_report(r, variance, flags)
    assert report.rank_corr > 0.1
    assert report.abs_return_high_bps > report.abs_return_low_bps
    assert 0 < report.share_high < 0.5


def test_regime_report_without_flags():
    r = garch_returns(400)
    variance = regime.garch_variance(r, min_obs=300, refit_every=100)
    report = regime.regime_report(r, variance, pd.Series(False, index=r.index))
    assert report.abs_return_high_bps == 0.0
    assert report.share_high == 0.0
    all_high = regime.regime_report(r, variance, pd.Series(True, index=r.index))
    assert all_high.abs_return_low_bps == 0.0


def test_arima_skill_beats_zero_on_predictable_returns():
    rng = np.random.default_rng(2)
    noise = rng.normal(0, 0.01, 900)
    returns = np.empty(900)
    returns[0] = noise[0]
    for t in range(1, 900):
        returns[t] = 0.5 * returns[t - 1] + noise[t]
    skill = forecast.arima_skill(pd.Series(returns), order=(1, 0, 0), min_obs=300, refit_every=150)
    assert skill.skill > 0.1
    assert skill.hit_rate > 0.6
    assert skill.observations == 600


def test_arima_skill_with_exogenous_and_on_noise():
    rng = np.random.default_rng(4)
    exog = pd.DataFrame({"x": rng.normal(size=700)})
    returns = pd.Series(0.5 * exog["x"].shift(1).fillna(0).to_numpy() + rng.normal(0, 0.5, 700))
    lagged = exog.shift(1).fillna(0.0)
    with_x = forecast.arima_skill(returns, lagged, order=(0, 0, 0), min_obs=300, refit_every=200)
    without = forecast.arima_skill(returns, None, order=(0, 0, 0), min_obs=300, refit_every=200)
    assert with_x.skill > 0.1
    assert without.skill < with_x.skill
    assert without.mse_zero == pytest.approx(with_x.mse_zero)
