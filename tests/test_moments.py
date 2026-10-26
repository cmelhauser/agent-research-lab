"""The moments study: volatility estimators, OLS forecasts, flags, PCA, variants and the report."""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, moments, portfolio


def bars(n=900, seed=1) -> pd.DataFrame:
    frame = prices(n, seed=seed)
    rng = np.random.default_rng(seed)
    frame["high"] = frame["close"] * (1 + rng.uniform(0.002, 0.03, n))
    frame["low"] = frame["close"] * (1 - rng.uniform(0.002, 0.03, n))
    return frame


def frames(n=900):
    return {
        "BTC-USD": bars(n, 1),
        "ETH-USD": bars(n, 2),
        "LTC-USD": bars(n, 3).iloc[100:].reset_index(drop=True),
    }


def test_expanding_ols_recovers_a_linear_relation_without_looking_ahead():
    rng = np.random.default_rng(0)
    x = np.column_stack([np.ones(600), rng.normal(size=600)])
    y = 2.0 + 3.0 * x[:, 1]
    pred = moments.expanding_ols(x, y, 100, 50)
    assert np.isnan(pred[:100]).all()
    assert np.allclose(pred[100:], y[100:], atol=1e-8)
    broken = y.copy()
    broken[300:] = 0.0  # rewriting the future cannot change an earlier prediction
    pred2 = moments.expanding_ols(x, broken, 100, 50)
    assert np.allclose(pred[:300], pred2[:300], equal_nan=True)
    assert np.isnan(moments.expanding_ols(x[:50], y[:50], 100, 50)).all()
    assert np.isnan(moments.expanding_ols(np.full((300, 2), np.nan), np.full(300, np.nan), 100, 50)).all()


def test_volatility_estimators_are_positive_and_use_only_the_past():
    b = bars()
    close = b["close"]
    base = moments.base_sigma(close)
    for sigma in (
        moments.ewma_sigma(close),
        moments.har_sigma(b, base),
        moments.garch_sigma(close, base),
    ):
        assert len(sigma) == len(close)
        assert (sigma.dropna() > 0).all()
    cut = 600
    truncated = b.iloc[:cut].reset_index(drop=True)
    for name, full, part in (
        ("ewma", moments.ewma_sigma(close), moments.ewma_sigma(truncated["close"])),
        (
            "har",
            moments.har_sigma(b, base),
            moments.har_sigma(truncated, moments.base_sigma(truncated["close"])),
        ),
        ("ar", moments.ar_forecast(close), moments.ar_forecast(truncated["close"])),
    ):
        assert np.allclose(full.iloc[:cut].to_numpy(), part.to_numpy(), equal_nan=True), name


def test_exposure_is_capped_and_flat_without_an_estimate():
    sigma = pd.Series([np.nan, 0.2, 0.4, 0.8])
    assert moments.exposure(sigma).tolist() == [0.0, 1.0, 1.0, 0.5]


def test_flags_fire_only_with_enough_history_and_on_extremes():
    close = bars()["close"]
    flag = moments.moment_flag(close)
    assert set(flag.unique()) <= {0.0, 1.0}
    assert flag.iloc[: moments.FLAG_MIN].sum() == 0
    series = pd.Series(np.arange(400.0))
    assert moments.expanding_flag(series, 0.8, True).iloc[-1] == 1.0
    assert moments.expanding_flag(series, 0.2, False).iloc[-1] == 0.0


def test_absorption_ratio_is_one_for_identical_assets_and_lower_for_independent_ones():
    rng = np.random.default_rng(0)
    walk = np.exp(np.cumsum(rng.normal(0, 0.02, 300)))
    same = pd.DataFrame({"a": walk, "b": walk * 2, "c": walk * 3})
    assert moments.absorption_ratio(same).iloc[-1] == pytest.approx(1.0)
    indep = pd.DataFrame({k: np.exp(np.cumsum(rng.normal(0, 0.02, 300))) for k in "abc"})
    assert moments.absorption_ratio(indep).iloc[-1] < 0.9
    assert np.isnan(moments.absorption_ratio(indep).iloc[0])
    flat = pd.DataFrame({k: np.ones(100) for k in "abc"})
    assert moments.absorption_ratio(flat).isna().all()  # no variation: no correlation matrix


def test_every_variant_produces_bounded_positions_and_returns_share_dates():
    inputs = moments.prepare(frames())
    for variant in (portfolio.CANDIDATE, *moments.VARIANTS):
        position = moments.positions(variant, inputs.bars["BTC-USD"], inputs)
        assert position.dropna().between(0.0, 1.0).all(), variant
    start = frames()["LTC-USD"][EVENT_TIME].min()
    returns = moments.variant_returns(inputs, start)
    assert list(returns.columns) == [portfolio.CANDIDATE, *moments.VARIANTS]
    assert returns.index.min() >= start
    assert len(returns) == len(returns.dropna())
    scaled = moments.variant_leg(portfolio.CANDIDATE, inputs, Costs(5.0, 5.0), 0.5)
    full = moments.variant_leg(portfolio.CANDIDATE, inputs, Costs(5.0, 5.0))
    assert scaled.held.sum() == pytest.approx(full.held.sum() / 2)


def test_judging_flags_a_risk_reducer_and_a_replacement():
    rng = np.random.default_rng(0)
    n = 6000
    base = rng.normal(0.0015, 0.02, n)
    index = pd.date_range("2018-01-01", periods=n, freq="D", tz="UTC")
    data = dict.fromkeys(moments.VARIANTS, base + 0.0008)
    data["ewma-vol"] = base * 0.5 + 0.0012  # half the volatility, a similar mean
    returns = pd.DataFrame({portfolio.CANDIDATE: base, **data}, index=index)
    judged = {j.verdict.name: j for j in moments.judge_all(returns)}
    assert judged["ewma-vol"].risk_reducer
    assert judged["ewma-vol"].vol_ratio < 0.9
    assert judged["har-vol"].verdict.qualifies
    assert not judged["har-vol"].risk_reducer  # same volatility as the candidate
    assert "meet the replacement rule" in moments.decision_text(list(judged.values()))
    assert "meet the risk-reducer rule" in moments.decision_text(list(judged.values()))
    worse = pd.DataFrame(
        {portfolio.CANDIDATE: base, **dict.fromkeys(moments.VARIANTS, base - 0.002)}, index=index
    )
    assert "nothing changes" in moments.decision_text(moments.judge_all(worse))


def test_loss_and_context_tables_have_the_documented_shapes():
    assert moments.qlike(np.array([1.0, 2.0]), np.array([1.0, 2.0])) == pytest.approx(0.0)
    assert moments.qlike(np.array([1.0]), np.array([4.0])) > 0
    b = bars()
    start = b[EVENT_TIME].iloc[300]
    quality = moments.variance_rows("BTC-USD", b, start)
    assert quality[0][1] == "30-day trailing (base)"
    assert quality[0][2] == pytest.approx(1.0)
    assert len(quality) == 4
    predictable = moments.predictability_rows("BTC-USD", b, start)
    assert len(predictable) == 4
    assert -1.0 < predictable[0][2] < 1.0


def test_the_diagnostic_compares_a_reducer_with_the_scaled_candidate():
    inputs = moments.prepare(frames())
    start = frames()["LTC-USD"][EVENT_TIME].min()
    returns = moments.variant_returns(inputs, start)
    judged = moments.judge_all(returns)
    assert "nothing to compare" in moments.diagnostic_text(inputs, [], returns)
    fake = moments.Judged(judged[0].verdict, 0.5, True)
    text = moments.diagnostic_text(inputs, [fake], returns)
    assert "scaled to ewma-vol's average exposure" in text
    assert "| ewma-vol |" in text


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    for key, product in (
        (classical.DAILY, "BTC-USD"),
        (portfolio.ETH_DAILY, "ETH-USD"),
        ("coinbase/candles/LTC-USD/86400", "LTC-USD"),
    ):
        store.write(key, frames()[product], [EVENT_TIME])
    out = tmp_path / "m.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "moments", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in (
        "## Headline numbers",
        "## Against the candidate",
        "## Diagnostic",
        "## Context: is direction",
    ):
        assert heading in text
    assert moments.moments_report(store, argparse.Namespace()).startswith("# Moments study")


def test_decision_text_for_a_lone_replacement_or_a_lone_risk_reducer():
    def judged(qualifies, reducer):
        verdict = portfolio.Verdict("har-vol", 0.9, 0.0, 0.1, True, 0.99, qualifies)
        return [moments.Judged(verdict, 0.5, reducer)]

    only_reducer = moments.decision_text(judged(False, True))
    assert "meet the risk-reducer rule" in only_reducer
    assert "replacement rule" not in only_reducer
    only_replacement = moments.decision_text(judged(True, False))
    assert "meet the replacement rule" in only_replacement
    assert "risk-reducer rule" not in only_replacement


def test_a_bad_tick_bar_does_not_inflate_the_range_volatility():
    """A day whose low is near zero (a Coinbase bad tick) counts as the clip, not as a 10x move."""
    bars = pd.DataFrame({"high": [101.0, 100.0], "low": [99.0, 0.001]})
    got = moments.parkinson(bars)
    clip = moments.MAX_LOG_RANGE**2 / (4 * math.log(2))
    assert got.iloc[1] == pytest.approx(clip)
    assert got.iloc[0] == pytest.approx(math.log(101 / 99) ** 2 / (4 * math.log(2)))
