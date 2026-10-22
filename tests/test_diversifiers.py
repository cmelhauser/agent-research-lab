"""The diversifier sleeves: ETF returns, calendars, the entry rule and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_ensemble import macro_frame

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, diversifiers, ensemble_two, portfolio
from lab.research.moments import Judged


def etf(n=900, seed=0, drift=0.0003, vol=0.01, start="2018-01-01"):
    days = pd.bdate_range(start, periods=n, tz="UTC")
    return pd.Series(
        100 * np.exp(np.cumsum(drift + np.random.default_rng(seed).normal(0, vol, n))), index=days
    )


def test_a_buy_and_hold_sleeve_just_earns_the_ticker_return():
    price = etf()
    out = diversifiers.asset_returns(price, etf(seed=1, drift=0.0001), trend=False)
    pd.testing.assert_series_equal(out, price.pct_change().fillna(0.0))


def test_the_trend_rule_acts_two_days_late_pays_for_switches_and_falls_back_to_cash():
    days = pd.bdate_range("2020-01-01", periods=400, tz="UTC")
    rising = pd.Series(np.linspace(100, 300, 400), index=days)
    cash = pd.Series(np.linspace(100, 102, 400), index=days)
    out = diversifiers.asset_returns(rising, cash, trend=True)
    assert out.iloc[:201].abs().max() < 0.001  # no signal for 200 days and a lag after it: only cash
    assert out.iloc[-1] == pytest.approx(rising.pct_change().iloc[-1])  # fully in the asset once trending
    falling = pd.Series(np.linspace(300, 100, 400), index=days)
    assert diversifiers.asset_returns(falling, cash, trend=True).iloc[-1] == pytest.approx(
        cash.pct_change().iloc[-1]
    )
    entry_day = out.index[201]  # the first day in the asset: the switch costs a side out and a side in
    asset_move = rising.pct_change().loc[entry_day]
    assert out.loc[entry_day] == pytest.approx(asset_move - 2 * diversifiers.COSTS.per_side)


def test_sleeves_weight_their_assets_and_calendar_days_without_trading_earn_nothing():
    prices_ = {t: etf(seed=i) for i, t in enumerate(["BIL", "GLD", "IEF", "SPY", "PDBC", "DBMF"])}
    prices_["BIL"] = etf(seed=9, drift=0.00005, vol=0.0005)
    for name in diversifiers.SLEEVES:
        out = diversifiers.sleeve_returns(prices_, name)
        assert out.notna().all()
        assert out.index.min() >= prices_["GLD"].index.min()
    calendar = pd.date_range("2020-01-01", "2020-03-01", freq="D", tz="UTC")
    sleeve = diversifiers.sleeve_returns(prices_, "managed-futures")
    daily = diversifiers.on_calendar(sleeve, calendar)
    weekends = daily[daily.index.dayofweek >= 5]
    assert (weekends == 0.0).all()
    assert len(daily) == len(calendar)


def test_weekly_returns_compound_the_days():
    index = pd.date_range("2020-01-06", periods=14, freq="D", tz="UTC")
    out = diversifiers.weekly(pd.Series(0.01, index=index))
    assert out.iloc[0] == pytest.approx(1.01**7 - 1.0)


def test_entry_needs_a_positive_sharpe_and_a_low_weekly_correlation():
    rng = np.random.default_rng(0)
    index = pd.date_range("2019-06-01", periods=1500, freq="D", tz="UTC")
    bucket = rng.normal(0.001, 0.02, 1500)
    frame = pd.DataFrame(
        {
            diversifiers.BUCKET: bucket,
            "defensive-trend": rng.normal(0.0004, 0.005, 1500),  # independent and positive: joins
            "faber-4": bucket * 0.9 + rng.normal(0, 0.002, 1500),  # tracks the bucket: too correlated
            "managed-futures": rng.normal(-0.001, 0.005, 1500),  # independent and losing: out
        },
        index=index,
    )
    entries = {e.name: e for e in diversifiers.entry_tests(frame)}
    assert entries["defensive-trend"].joins
    assert not entries["faber-4"].joins
    assert entries["faber-4"].corr > diversifiers.MAX_WEEKLY_CORR
    assert not entries["managed-futures"].joins
    assert entries["managed-futures"].sharpe < 0


def test_decision_text_covers_no_sleeve_and_each_outcome():
    none = [diversifiers.Entry("faber-4", 0.5, 0.9, 0.9, False)]
    assert "no ensemble is built" in diversifiers.decision_text(none, None)
    joined = [diversifiers.Entry("faber-4", 0.5, 0.1, 0.1, True)]

    def judged(qualifies, reducer):
        return Judged(portfolio.Verdict("ensemble", 0.9, 0.0, 0.1, True, 0.99, qualifies), 0.5, reducer)

    assert "meets the replacement rule" in diversifiers.decision_text(joined, judged(True, False))
    assert "meets the risk-reducer rule" in diversifiers.decision_text(joined, judged(False, True))
    assert "meets neither rule" in diversifiers.decision_text(joined, judged(False, False))


def test_mix_rows_cover_the_three_weightings():
    index = pd.date_range("2020-01-01", periods=300, freq="D", tz="UTC")
    rng = np.random.default_rng(1)
    frame = pd.DataFrame(
        {diversifiers.BUCKET: rng.normal(0.001, 0.02, 300), "faber-4": rng.normal(0.0003, 0.004, 300)},
        index=index,
    )
    rows = diversifiers.mix_rows(frame, ["faber-4"])
    assert rows[0][0].startswith("100%")
    assert rows[-1][2] < rows[0][2]  # more sleeves, less volatility


def write_store(tmp_path):
    store = Store(tmp_path / "data")
    btc, eth = prices(1800, seed=1, drift=0.0008), prices(1800, seed=2, drift=0.0008)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.date_range("2018-06-01", periods=1800, freq="D", tz="UTC")
        frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    for i, (dataset, _) in enumerate(ensemble_two.FILTERS.values(), start=5):
        store.write(dataset, macro_frame(2400, seed=i), [EVENT_TIME])
    for i, ticker in enumerate(["BIL", "GLD", "IEF", "SPY", "PDBC", "DBMF"]):
        close = etf(1400, seed=i, start="2018-06-01")
        frame = pd.DataFrame(
            {
                EVENT_TIME: close.index,
                AVAILABLE_AT: close.index + pd.Timedelta(days=1),
                "symbol": ticker,
                "adjclose": close.to_numpy(),
                "close": close.to_numpy(),
                "dividend": 0.0,
            }
        )
        store.write(diversifiers.DATASET.format(ticker), frame, ["symbol", EVENT_TIME])
    return store


def test_report_end_to_end(tmp_path, capsys):
    store = write_store(tmp_path)
    out = tmp_path / "d.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "diversifiers", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## Who earns a place" in text
    assert "## Sharpe by calendar year" in text
    assert diversifiers.diversifiers_report(store, argparse.Namespace()).startswith("# Diversifier sleeves")


def test_report_when_a_sleeve_joins_shows_the_ensemble_and_the_mixes(tmp_path, monkeypatch):
    store = write_store(tmp_path)
    monkeypatch.setattr(
        diversifiers,
        "entry_tests",
        lambda returns: [diversifiers.Entry(n, 0.5, 0.1, 0.1, n == "faber-4") for n in diversifiers.SLEEVES],
    )
    text = diversifiers.diversifiers_report(store, argparse.Namespace())
    assert "## The ensemble against the crypto bucket" in text
    assert "## Descriptive, not a decision input" in text
    assert "Joined the ensemble: `faber-4`" in text


def test_report_when_no_sleeve_joins_builds_no_ensemble(tmp_path, monkeypatch):
    store = write_store(tmp_path)
    monkeypatch.setattr(
        diversifiers,
        "entry_tests",
        lambda returns: [diversifiers.Entry(n, -0.1, 0.9, 0.9, False) for n in diversifiers.SLEEVES],
    )
    text = diversifiers.diversifiers_report(store, argparse.Namespace())
    assert "No sleeve earns a place" in text
    assert "## The ensemble against the crypto bucket" not in text
