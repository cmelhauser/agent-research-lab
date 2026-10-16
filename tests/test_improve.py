"""The improvements study: Donchian state, legs, inverse-volatility weights, interest and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.research import classical, improve, portfolio


def test_donchian_enters_on_a_breakout_and_leaves_on_a_breakdown():
    close = pd.Series([10.0] * 5 + [11.0, 12.0, 13.0, 12.5, 9.0, 8.0, 8.5])
    state = improve.donchian_state(close, 4)
    assert state.iloc[:5].tolist() == [0.0] * 5  # not enough history, then flat
    assert state.iloc[5] == 1.0  # a close above the previous four closes' high
    assert state.iloc[7] == 1.0
    assert state.iloc[9] == 0.0  # a close below the previous two closes' low
    assert state.iloc[-1] == 0.0
    short = improve.donchian_state(pd.Series([1.0, 2.0]), 4)
    assert short.tolist() == [0.0, 0.0]


def test_breakout_rule_is_between_flat_and_fully_invested():
    close = prices()["close"]
    rule = improve.breakout_rule(close)
    assert rule.between(0.0, 1.0).all()
    assert not rule.equals(portfolio.ensemble_rule(close))


def two_assets():
    return prices(900, seed=1), prices(900, seed=2)


def test_legs_report_the_exposure_actually_held():
    btc, _ = two_assets()
    leg = improve.run_leg(btc, portfolio.single_rule, Costs(5.0, 5.0))
    assert leg.held.between(0.0, 1.0).all()
    assert leg.returns.index.equals(leg.held.index)
    assert leg.held.iloc[0] == 0.0
    mix = improve.average(leg, leg)
    pd.testing.assert_series_equal(mix.returns, leg.returns)


def test_strategies_share_dates_and_inverse_vol_leans_to_the_calmer_asset():
    btc, eth = two_assets()
    legs = improve.strategies(btc, eth, Costs(5.0, 5.0))
    assert set(legs) == {portfolio.INCUMBENT, portfolio.CANDIDATE, *improve.NEW_VARIANTS}
    assert len({len(leg.returns) for leg in legs.values()}) == 1
    assert all(leg.returns.index.equals(legs[portfolio.INCUMBENT].returns.index) for leg in legs.values())
    calm = btc.copy()
    calm["close"] = 100 * np.exp(
        np.cumsum(np.full(len(calm), 0.0003) + np.random.default_rng(0).normal(0, 0.001, len(calm)))
    )
    calm["open"] = calm["close"].shift(1).fillna(100.0)
    wild = eth
    btc_leg = improve.run_leg(calm, portfolio.ensemble_rule, Costs())
    eth_leg = improve.run_leg(wild, portfolio.ensemble_rule, Costs())
    mixed = improve.inverse_vol(calm, wild, btc_leg, eth_leg)
    index = mixed.returns.index
    # With a much calmer BTC the combined return follows the BTC leg more closely than the ETH leg.
    gap_btc = (mixed.returns - btc_leg.returns.reindex(index)).abs().mean()
    gap_eth = (mixed.returns - eth_leg.returns.reindex(index)).abs().mean()
    assert gap_btc < gap_eth


def test_interest_uses_only_rates_already_published_and_only_on_uninvested_capital():
    index = pd.date_range("2020-01-10", periods=4, freq="D", tz="UTC")
    rates = pd.DataFrame(
        {
            EVENT_TIME: utc(pd.to_datetime(["2020-01-08", "2020-01-11"])),
            AVAILABLE_AT: utc(pd.to_datetime(["2020-01-09", "2020-01-12"])),
            "value": [3.65, 7.30],
        }
    )
    rate = improve.daily_cash_rate(rates, index)
    assert rate.iloc[0] == pytest.approx(0.0001)  # 3.65% a year, published on the 9th
    assert rate.iloc[1] == pytest.approx(0.0001)  # the new rate is not known until the 12th
    assert rate.iloc[2] == pytest.approx(0.0002)
    early = improve.daily_cash_rate(rates, pd.date_range("2020-01-01", periods=2, freq="D", tz="UTC"))
    assert early.tolist() == [0.0, 0.0]  # before any publication
    leg = improve.Leg(
        pd.Series([0.01, 0.01, 0.01, 0.01], index=index), pd.Series([1.0, 0.5, 0.0, 0.0], index=index)
    )
    paid = improve.with_interest(leg, rate)
    assert paid.iloc[0] == pytest.approx(0.01)  # fully invested earns no interest
    assert paid.iloc[1] == pytest.approx(0.01 + 0.5 * 0.0001)
    assert paid.iloc[3] == pytest.approx(0.01 + 0.0002)


def test_tables_have_the_documented_shapes():
    btc, eth = two_assets()
    costs = improve.cost_rows(btc, eth)
    assert len(costs) == 2 * len(improve.COST_LEVELS)
    assert costs[0][3] >= costs[-2][3] - 1.0  # a sanity bound only: higher costs never help much
    legs = improve.strategies(btc, eth, Costs(5.0, 5.0))
    rate = pd.Series(0.0001, index=legs[portfolio.INCUMBENT].returns.index)
    rows = improve.interest_rows(legs, rate)
    assert [r[0] for r in rows] == [portfolio.INCUMBENT, portfolio.CANDIDATE]
    assert all(r[3] >= r[2] for r in rows)  # interest never lowers the Sharpe at a positive rate


def test_decision_text_names_a_qualifier_or_the_negative_result():
    none = [portfolio.Verdict("breakout-ensemble", 0.5, 0.0, 0.1, True, 0.9, False)]
    assert "Neither new variant qualifies" in improve.decision_text(none)
    some = [portfolio.Verdict("inverse-vol", 0.9, 0.0, 0.1, True, 0.9, True)]
    text = improve.decision_text(some)
    assert "`inverse-vol` qualifies" in text
    assert "second shadow paper account" in text


def effr(days):
    start = pd.Timestamp("2016-03-01", tz="UTC")
    index = pd.date_range(start, periods=days, freq="D")
    return pd.DataFrame(
        {EVENT_TIME: index, AVAILABLE_AT: index + pd.Timedelta(days=2), "series": "EFFR", "value": 1.0}
    )


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900, seed=1), [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, prices(900, seed=2), [EVENT_TIME])
    store.write(improve.RATE_SERIES, effr(2000), [EVENT_TIME])
    out = tmp_path / "i.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "improvements", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in (
        "## A. Higher costs",
        "## B. Interest on flat days",
        "## C and D.",
        "## Sharpe by calendar year",
    ):
        assert heading in text
    assert improve.improvements_report(store, argparse.Namespace()).startswith("# Improvements study")
