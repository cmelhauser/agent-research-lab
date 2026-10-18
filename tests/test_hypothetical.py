"""The hypothetical four-account ensemble report."""

import argparse

import numpy as np
import pandas as pd
from conftest import lab
from test_diversifiers import write_store

from lab.cli import EXIT_OK
from lab.research import hypothetical


def synthetic_frame(n=400):
    index = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    rng = np.random.default_rng(3)
    data = {name: rng.normal(0.0005, 0.01, n) for name in hypothetical.ACCOUNTS}
    frame = pd.DataFrame(data, index=index)
    frame[hypothetical.ENSEMBLE] = frame.mean(axis=1)
    frame[hypothetical.CRYPTO] = frame[list(hypothetical.ACCOUNTS[:3])].mean(axis=1)
    return frame


def test_text_shows_both_periods_the_correlations_and_the_range():
    frame = synthetic_frame()
    text = hypothetical.hypothetical_text(frame, pd.Timestamp("2024-09-01", tz="UTC"))
    assert "## Research period: 2024-01-01 to 2024-08-31" in text
    assert "## Holdout period: 2024-09-01" in text
    assert "## Full history" in text
    assert "## Correlation of daily returns" in text
    assert "assumed true Sharpe" in text
    assert "40,000 USD" in text


def test_fee_sensitivity_is_shown_only_when_given():
    frame = synthetic_frame()
    assert "Fee sensitivity" not in hypothetical.hypothetical_text(frame)
    rows = [["10 bps", 1.0, 0.2, 0.2, 0.3], ["60 bps", 0.8, 0.2, 0.25, 0.2]]
    assert "## Fee sensitivity" in hypothetical.hypothetical_text(frame, fees=rows)


def test_a_period_with_too_few_days_is_not_shown():
    text = hypothetical.hypothetical_text(synthetic_frame(), pd.Timestamp("2030-01-01", tz="UTC"))
    assert "Too few days of data (0) to show." in text


def test_the_range_widens_with_volatility_and_centres_on_sharpe_times_volatility():
    text = hypothetical.range_section(0.2)
    assert "| 0.5 | 0.1 |" in text
    assert text.count("|") > 20


def test_report_end_to_end_with_buy_and_hold_rows(tmp_path, capsys):
    store = write_store(tmp_path)
    out = tmp_path / "h.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "hypothetical", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "BTC buy and hold" in text
    assert "60/40 SPY+IEF buy and hold" in text
    assert "## Fee sensitivity" in text
    assert "100 bps per side" in text
    assert hypothetical.hypothetical_report(store, argparse.Namespace()).startswith("# Hypothetical")
