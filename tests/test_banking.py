"""The profit-banking simulation: quarter ends, banking rules, accounting and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import banking, classical, improve, portfolio

NONE, BANK_25, BANK_50, REBALANCE = banking.RULES


def test_quarter_ends_are_the_last_available_day_of_each_quarter():
    index = pd.date_range("2020-02-20", "2020-08-10", freq="D", tz="UTC")
    ends = banking.quarter_ends(index)
    flagged = [f"{d:%Y-%m-%d}" for d in index[ends.to_numpy()]]
    assert flagged == ["2020-03-31", "2020-06-30", "2020-08-10"]


def test_high_water_mark_banking_moves_a_share_of_the_gain_only():
    assert banking.apply_rule(BANK_50, 12_000.0, 100.0, 10_000.0) == (11_000.0, 1_100.0, 11_000.0)
    assert banking.apply_rule(BANK_25, 8_000.0, 100.0, 10_000.0) == (
        8_000.0,
        100.0,
        10_000.0,
    )  # below the mark
    assert banking.apply_rule(NONE, 12_000.0, 100.0, 10_000.0) == (12_000.0, 100.0, 10_000.0)
    assert banking.apply_rule(REBALANCE, 12_000.0, 4_000.0, 10_000.0) == (8_000.0, 8_000.0, 10_000.0)


def test_simulation_conserves_wealth_without_returns_and_interest():
    index = pd.date_range("2020-01-01", "2020-12-31", freq="D", tz="UTC")
    flat = pd.Series(0.0, index=index)
    zero = pd.Series(0.0, index=index)
    for rule in banking.RULES:
        values = banking.simulate(flat, zero, rule, index.min())
        assert (values["sleeve"] + values["bank"]).round(6).eq(banking.START_VALUE).all(), rule.name


def test_banking_after_a_rise_protects_the_banked_amount_from_a_later_crash():
    index = pd.date_range("2020-01-01", "2020-12-31", freq="D", tz="UTC")
    returns = pd.Series(0.0, index=index)
    returns[index < "2020-04-01"] = 0.01  # a rise, then a crash after the first quarter end
    returns[(index >= "2020-04-01") & (index < "2020-07-01")] = -0.02
    zero = pd.Series(0.0, index=index)
    kept = banking.simulate(returns, zero, NONE, index.min())
    banked = banking.simulate(returns, zero, BANK_50, index.min())
    assert banked["bank"].iloc[-1] > 0
    assert banked["bank"].iloc[-1] == pytest.approx(banked["bank"].iloc[100])  # never touched again
    assert (banked["sleeve"] + banked["bank"]).iloc[-1] > (kept["sleeve"] + kept["bank"]).iloc[-1]
    interest = banking.simulate(returns, pd.Series(0.0001, index=index), BANK_50, index.min())
    assert interest["bank"].iloc[-1] > banked["bank"].iloc[-1]


def test_summary_row_reports_the_documented_measures():
    index = pd.date_range("2020-01-01", periods=365, freq="D", tz="UTC")
    values = pd.DataFrame({"sleeve": np.linspace(10_000, 20_000, 365), "bank": 0.0}, index=index)
    row = banking.summary_row(BANK_25, values)
    assert row[0] == "bank-25"
    assert row[1] == pytest.approx(2.0)
    assert row[2] == pytest.approx(1.0, abs=0.01)
    assert row[3] == 0.0
    assert row[4] == pytest.approx(1.0)
    assert row[5] == 0.0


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
    out = tmp_path / "b.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "banking", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert text.count("## Starting") == 3
    assert "rebalance-50" in text
    assert banking.banking_report(store, argparse.Namespace()).startswith("# Profit banking")
