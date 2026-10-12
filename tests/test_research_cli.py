"""`lab research` reports, end to end on the synthetic store."""

import pandas as pd
import pytest
from conftest import lab
from test_research_timeframe import handmade

from lab.cli import EXIT_OK
from lab.research import cli, timeframe


def run(research_store, tmp_path, capsys, *args):
    out = tmp_path / "report.md"
    code = lab(tmp_path, "research", "--data-dir", str(research_store.root), *args, "--out", str(out))
    assert code == EXIT_OK
    assert f"wrote {out}" in capsys.readouterr().out
    return out.read_text(encoding="utf-8")


def test_leads_report(research_store, tmp_path, capsys):
    text = run(research_store, tmp_path, capsys, "leads")
    assert text.startswith("# Macro and market leads")
    assert "locked holdout" in text
    assert "sha256" in text
    assert "Series that lead BTC after correction: dollar." in text
    assert "| log BTC price |" in text
    assert "All series together" in text


def test_leads_report_without_a_lead(research_store, tmp_path, capsys, monkeypatch):
    quiet = pd.DataFrame({"cause": ["dollar"], "lags": [1], "p": [0.5], "q": [0.5]})
    monkeypatch.setattr(cli.leads, "lead_table", lambda *_a: quiet)
    text = run(research_store, tmp_path, capsys, "leads")
    assert "**No series leads BTC daily returns**" in text


def test_regime_and_forecast_reports(research_store, tmp_path, capsys):
    regime_text = run(research_store, tmp_path, capsys, "regime")
    assert "rank correlation" in regime_text
    assert "says nothing about direction" in regime_text
    forecast_text = run(research_store, tmp_path, capsys, "forecast")
    assert "ARIMA(1,0,1)" in forecast_text
    assert "SARIMAX(1,0,1) + lagged macro" in forecast_text
    assert "2 models were tried" in forecast_text


def test_scan_report(research_store, tmp_path, capsys):
    text = run(research_store, tmp_path, capsys, "scan", "--timeframes", "15m,1h", "--cost-bps", "5")
    assert text.startswith("# Timeframe scan")
    assert "54 tests were run (2 timeframes x 9 signals x 3 horizons)" in text
    assert "5 bps round-trip" in text
    assert "binance/spot/klines/BTCUSDT/15m" in text
    assert "BTCUSDT/5m" not in text


def scan_with(monkeypatch, rows):
    monkeypatch.setattr(timeframe, "scan", lambda *_a: handmade(rows))


def test_scan_verdicts(research_store, tmp_path, capsys, monkeypatch):
    scan_with(monkeypatch, [["1h", "bos", 1, 50, 0.04, 0.001, 30.0, 10.0, 0.5, 0.01]])
    paying = run(research_store, tmp_path, capsys, "scan", "--timeframes", "1h")
    assert "Best significant net edge: **bos h=1** on **1h** at 10 bps" in paying
    assert "## Significant tests with a positive net edge\n\n| timeframe" in paying
    scan_with(monkeypatch, [["1h", "bos", 1, 50, 0.04, 0.001, 30.0, -10.0, 0.5, 0.01]])
    losing = run(research_store, tmp_path, capsys, "scan", "--timeframes", "1h")
    assert "**No statistically significant signal has a positive net edge" in losing
    assert "## Significant tests with a positive net edge\n\nNone." in losing


def test_default_output_location(research_store, tmp_path, capsys):
    code = lab(tmp_path, "research", "--data-dir", str(research_store.root), "regime")
    assert code == EXIT_OK
    capsys.readouterr()
    assert (tmp_path / "docs" / "research" / "results" / "volatility-regime.md").exists()


def test_report_names_cover_every_report_and_a_report_is_required():
    assert set(cli.REPORTS) == set(cli.NAMES)
    with pytest.raises(SystemExit):
        lab(".", "research")
