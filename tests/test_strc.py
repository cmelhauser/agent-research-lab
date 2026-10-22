"""The STRC banking simulation: availability, deposits, accounting and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.paper import cli as paper_cli
from lab.research import banking, classical, improve, portfolio, strc

BANK_50 = next(rule for rule in banking.RULES if rule.name == "bank-50")
NONE = banking.RULES[0]


def strc_frame(days, closes):
    index = pd.date_range("2018-06-01", periods=days, freq="B", tz="UTC")
    return pd.DataFrame(
        {
            EVENT_TIME: index,
            AVAILABLE_AT: index + pd.Timedelta(days=1),
            "adjclose": closes,
            "close": closes,
            "dividend": 0.0,
        }
    )


def test_strc_returns_use_only_days_already_available():
    frame = strc_frame(5, [100.0, 101.0, 102.0, 103.0, 104.0])
    now = frame[AVAILABLE_AT].iloc[2]  # the first three days are available
    returns = strc.strc_returns(frame, now)
    assert len(returns) == 3
    assert returns.iloc[0] == 0.0
    assert returns.iloc[1] == pytest.approx(0.01)


def test_deposits_go_where_the_destination_says():
    start = strc.Balances(1000.0, 100.0, 300.0)
    assert strc.deposit("T-bills (fed funds)", start, 50.0) == strc.Balances(1000.0, 150.0, 300.0)
    assert strc.deposit("STRC", start, 50.0) == strc.Balances(1000.0, 100.0, 350.0)
    assert strc.deposit("half and half", start, 100.0) == strc.Balances(1000.0, 250.0, 250.0)


def test_simulation_conserves_wealth_with_no_returns_and_banks_into_the_chosen_place():
    index = pd.date_range("2020-01-01", "2020-12-31", freq="D", tz="UTC")
    zero = pd.Series(0.0, index=index)
    rises = pd.Series(0.0, index=index)
    rises[index < "2020-04-01"] = 0.01
    for destination in strc.DESTINATIONS:
        values = strc.simulate(zero, zero, zero, BANK_50, destination)
        assert (values["sleeve"] + values["bank"]).round(6).eq(banking.START_VALUE).all()
    tail = pd.Series(0.001, index=index)
    cash = strc.simulate(rises, zero, tail, BANK_50, "T-bills (fed funds)")
    stock = strc.simulate(rises, zero, tail, BANK_50, "STRC")
    assert cash["bank"].iloc[-1] > 0
    assert stock["bank"].iloc[-1] > cash["bank"].iloc[-1]  # the banked money earned STRC's return
    assert (strc.simulate(rises, zero, tail, NONE, "STRC")["bank"] == 0).all()


def test_summary_row_scales_the_stress_loss_by_the_destination():
    index = pd.date_range("2020-01-01", periods=10, freq="D", tz="UTC")
    values = pd.DataFrame({"sleeve": 1000.0, "bank": np.linspace(0, 1000, 10)}, index=index)
    tail = pd.Series([0.0, -0.1, 0.05, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0], index=index)
    cash = strc.summary_row(BANK_50, "T-bills (fed funds)", values, tail)
    stock = strc.summary_row(BANK_50, "STRC", values, tail)
    half = strc.summary_row(BANK_50, "half and half", values, tail)
    assert cash[5] == 0.0
    assert cash[6] == 0.0
    assert stock[5] == pytest.approx(1000.0 * strc.OBSERVED_FALL)
    assert half[5] == pytest.approx(500.0 * strc.OBSERVED_FALL)
    assert stock[6] == pytest.approx(0.1)


def test_per_thousand_rows_grow_with_their_returns():
    index = pd.date_range("2020-01-01", periods=3, freq="D", tz="UTC")
    rows = strc.per_thousand_rows(pd.Series(0.01, index=index), pd.Series([0.0, -0.5, 1.0], index=index))
    assert rows[0][1] == pytest.approx(1000 * 1.01**3)
    assert rows[1][1] == pytest.approx(1000.0 * 0.5 * 2.0)
    assert rows[1][3] == pytest.approx(0.5)


def effr(days):
    index = pd.date_range("2016-03-01", periods=days, freq="D", tz="UTC")
    return pd.DataFrame(
        {EVENT_TIME: index, AVAILABLE_AT: index + pd.Timedelta(days=2), "series": "EFFR", "value": 2.0}
    )


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(2000, seed=1), [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, prices(2000, seed=2), [EVENT_TIME])
    store.write(improve.RATE_SERIES, effr(2200), [EVENT_TIME])
    closes = 100.0 * np.exp(np.cumsum(np.random.default_rng(0).normal(0.0005, 0.01, 250)))
    store.write(strc.STRC_DATASET, strc_frame(250, closes), [EVENT_TIME])
    out = tmp_path / "s.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "strc", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "STRC does not provide it" in text
    assert "## Context, added after" in text
    assert text.count("bank-50") == 3
    assert strc.strc_report(store, argparse.Namespace()).startswith("# Banking into STRC")


def watch_frame():
    closes = [100.0, 99.0, 98.0, 97.0, 96.0, 94.0, 95.0]
    frame = strc_frame(7, closes)
    frame["close"] = closes
    frame["dividend"] = [0.0, 0.85, 0.0, 0.0, 0.0, 0.0, 0.0]
    return frame


def test_the_watch_note_reports_the_close_the_week_the_drawdown_and_the_dividend():
    frame = watch_frame()
    note = strc.watch_text(frame, frame[AVAILABLE_AT].iloc[-1])
    assert "watch-only" in note
    assert "Last close 95.00" in note
    assert "-4.0% over five trading days" in note  # 95 against 99 five days earlier
    assert "-5.0% from its highest close (100.00)" in note
    assert "lowest close 94.00" in note
    assert "1 closes below 95" in note
    assert "last dividend 0.85 per share on" in note
    frame["dividend"] = 0.0
    assert "no dividend recorded" in strc.watch_text(frame, frame[AVAILABLE_AT].iloc[-1])
    assert "not enough stored days" in strc.watch_text(frame, frame[AVAILABLE_AT].iloc[2])


def test_the_watch_command_needs_stored_prices_then_prints_the_note(tmp_path, capsys):
    assert lab(tmp_path, "paper", "watch") == paper_cli.EXIT_OK
    assert "no stored prices yet" in capsys.readouterr().out
    store = Store(tmp_path / "data")
    store.write(strc.STRC_DATASET, watch_frame(), [EVENT_TIME])
    assert lab(tmp_path, "paper", "watch") == EXIT_OK
    assert "STRC watch (watch-only" in capsys.readouterr().out


def test_rebalanced_portfolios_restore_their_weights_each_quarter():
    index = pd.date_range("2020-01-01", "2020-07-31", freq="D", tz="UTC")
    frame = pd.DataFrame({"a": 0.0, "b": 0.0}, index=index)
    frame.loc[index < "2020-02-01", "a"] = 0.01  # only a rises, in January
    both = strc.rebalanced(frame, {"a": 0.5, "b": 0.5})
    assert (1.0 + both).prod() == pytest.approx(1.0 + 0.5 * ((1.01**31) - 1.0))
    alone = strc.rebalanced(frame, {"a": 1.0})
    assert (1.0 + alone).prod() == pytest.approx(1.01**31)
    # After the March quarter end the weights are 50/50 again, so a later rise in b adds half of itself.
    later = frame.copy()
    later.loc[index >= "2020-04-01", "b"] = 0.001
    split = strc.rebalanced(later, {"a": 0.5, "b": 0.5})
    assert (1.0 + split.loc["2020-04-01":]).prod() > 1.0


def test_core_rows_cover_every_portfolio_and_order_by_risk():
    index = pd.date_range("2020-01-01", periods=400, freq="D", tz="UTC")
    rng = np.random.default_rng(0)
    returns = pd.DataFrame(
        {
            "sleeve": rng.normal(0.0005, 0.02, 400),
            "cash": 0.0001,
            "strc": rng.normal(0.0004, 0.005, 400),
        },
        index=index,
    )
    rows = strc.core_rows(returns, returns["cash"])
    assert [r[0] for r in rows] == [name for name, _ in strc.CORE_PORTFOLIOS]
    assert all(len(r) == 6 for r in rows)
    vols = {r[0]: r[3] for r in rows}
    assert vols["sleeve only"] > vols["50/50 sleeve and cash"]  # cash lowers volatility
    assert vols["sleeve only"] > vols["STRC only"]
