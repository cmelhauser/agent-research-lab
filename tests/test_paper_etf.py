"""The diversifier ETF paper account: targets, the daily decision, tracking and the command line."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import Store
from lab.errors import DataError
from lab.paper import cli, etf, runner

COSTS = (5.0, 5.0)
THURSDAY = datetime(2026, 3, 12, 15, 0, tzinfo=UTC)
TRENDS = {"GLD": 0.003, "SPY": 0.003, "DBMF": 0.002, "BIL": 0.0001, "IEF": -0.003, "PDBC": -0.003}


def bars(ticker: str, last: str, n=330) -> pd.Series:
    """Weekday adjusted closes ending on `last` (one fixed path per ticker, cut short), drifting by TRENDS."""
    days = pd.bdate_range(end="2026-03-31", periods=n + 14, tz="UTC")
    steps = TRENDS[ticker] + np.random.default_rng(sum(map(ord, ticker))).normal(0, 0.002, len(days))
    path = pd.Series(100 * np.exp(np.cumsum(steps)), index=days)
    return path[path.index <= pd.Timestamp(last, tz="UTC")].iloc[-n:]


def market(last: str, **override: pd.Series) -> FakeClient:
    """A fake Yahoo serving every ticker's daily bars up to `last` (or a given series)."""

    def route(url, _params):
        ticker = url.rsplit("/", 1)[1]
        series = override.get(ticker, bars(ticker, last))
        return {
            "chart": {
                "result": [
                    {
                        "timestamp": [int(t.timestamp()) for t in series.index],
                        "indicators": {
                            "quote": [
                                {
                                    "open": series.tolist(),
                                    "high": series.tolist(),
                                    "low": series.tolist(),
                                    "close": series.tolist(),
                                    "volume": [1] * len(series),
                                }
                            ],
                            "adjclose": [{"adjclose": series.tolist()}],
                        },
                    }
                ]
            }
        }

    return FakeClient(route)


def test_targets_split_into_thirds_and_trend_assets_in_a_downtrend_go_to_bills():
    prices = {t: bars(t, "2026-03-11") for t in etf.TICKERS}
    targets = etf.target_weights(prices, pd.Timestamp("2026-03-12", tz="UTC"))
    assert sum(targets.values()) == pytest.approx(1.0)
    assert targets["GLD"] == pytest.approx(0.25)  # half of defensive-trend, a quarter of faber-4
    assert targets["SPY"] == pytest.approx(1 / 12)
    assert targets["DBMF"] == pytest.approx(1 / 3)  # held without a trend rule
    assert targets["BIL"] == pytest.approx(1 / 3)  # IEF twice and PDBC once are off
    assert "IEF" not in targets
    assert "PDBC" not in targets


def test_expected_bar_skips_weekends():
    assert etf.expected_bar(pd.Timestamp("2026-03-12", tz="UTC")) == pd.Timestamp("2026-03-11", tz="UTC")
    assert etf.expected_bar(pd.Timestamp("2026-03-16", tz="UTC")) == pd.Timestamp("2026-03-13", tz="UTC")
    assert etf.expected_bar(pd.Timestamp("2026-03-15", tz="UTC")) == pd.Timestamp("2026-03-13", tz="UTC")


def test_decide_refuses_short_or_stale_history():
    today = pd.Timestamp("2026-03-12", tz="UTC")
    short = {t: bars(t, "2026-03-11", n=100) for t in etf.TICKERS}
    assert etf.decide(short, today) == "not enough price history yet"
    stale = {t: bars(t, "2026-02-01") for t in etf.TICKERS}
    assert etf.decide(stale, today) == "the price data is stale"
    fresh = etf.decide({t: bars(t, "2026-03-11") for t in etf.TICKERS}, today)
    assert fresh.latest == pd.Timestamp("2026-03-11", tz="UTC")


def test_first_run_buys_the_targets_pays_costs_and_logs(tmp_path):
    store = Store(tmp_path / "data")
    result = etf.run_etf(tmp_path, store, market("2026-03-11"), THURSDAY, COSTS)
    assert result.status == "decided"
    assert sum(result.targets.values()) == pytest.approx(1.0)
    turnover = 0.25 + 1 / 12 + 1 / 3 + (1 - 1 / 3)
    assert result.equity == pytest.approx(10_000 * (1 - turnover * 0.001))
    path = runner.folder(tmp_path, etf.RULE)
    assert {row["asset"] for row in runner.read_log(path, "trades.jsonl")} == {"BIL", "GLD", "SPY", "DBMF"}
    assert runner.read_log(path, "equity.jsonl")[0]["bar"] == "2026-03-11"
    again = etf.run_etf(tmp_path, store, market("2026-03-11"), THURSDAY + timedelta(hours=2), COSTS)
    assert again.status == "already decided today"


def test_a_new_day_earns_the_bars_return_and_a_missing_new_bar_changes_nothing(tmp_path):
    store = Store(tmp_path / "data")
    etf.run_etf(tmp_path, store, market("2026-03-11"), THURSDAY, COSTS)
    path = runner.folder(tmp_path, etf.RULE)
    first = etf.load_state(path)
    friday = THURSDAY + timedelta(days=1)
    same = etf.run_etf(tmp_path, store, market("2026-03-11"), friday, COSTS)  # Yahoo has no new bar yet
    assert same.status == "no new trading day yet"
    assert etf.load_state(path).equity == pytest.approx(first.equity)
    assert etf.load_state(path).last_decision == "2026-03-12"  # not marked decided: the next hour asks again
    monday = datetime(2026, 3, 16, 15, 0, tzinfo=UTC)
    moved = etf.run_etf(tmp_path, store, market("2026-03-13"), monday, COSTS)
    assert moved.status == "decided"
    assert moved.equity != pytest.approx(first.equity)
    assert etf.load_state(path).last_bar == "2026-03-13"
    sunday = datetime(2026, 3, 22, 9, 0, tzinfo=UTC)  # the newest weekday bar (Friday the 20th) is not here
    quiet = FakeClient(lambda *_: pytest.fail("no request expected"))
    assert etf.run_etf(tmp_path, store, market("2026-03-13"), monday + timedelta(hours=1), COSTS).status == (
        "already decided today"
    )
    friday_state = etf.load_state(path)
    friday_state.last_bar = "2026-03-20"
    etf.save_state(path, friday_state)
    assert etf.run_etf(tmp_path, store, quiet, sunday, COSTS).status == "no new trading day yet"


def test_it_waits_when_prices_are_missing(tmp_path):
    store = Store(tmp_path / "data")
    stale = etf.run_etf(tmp_path, store, market("2026-01-02"), THURSDAY, COSTS)
    assert stale.status == "the price data is stale"
    assert etf.load_state(runner.folder(tmp_path, etf.RULE)) is None


def test_the_report_needs_two_days_then_compares_with_the_sleeves_backtest(tmp_path):
    store = Store(tmp_path / "data")
    assert "Not enough days" in etf.etf_report(tmp_path, store, Costs())
    etf.run_etf(tmp_path, store, market("2026-03-11"), THURSDAY, COSTS)
    etf.run_etf(tmp_path, store, market("2026-03-12"), THURSDAY + timedelta(days=1), COSTS)
    etf.run_etf(tmp_path, store, market("2026-03-13"), THURSDAY + timedelta(days=4), COSTS)
    text = etf.etf_report(tmp_path, store, Costs())
    assert "# Paper trading: diversifier-etf" in text
    assert "latest gap to backtest" in text
    assert "tracking the backtest" in text
    assert "GLD 25%" in text


def test_a_large_gap_is_flagged_as_drift(tmp_path):
    store = Store(tmp_path / "data")
    etf.run_etf(tmp_path, store, market("2026-03-11"), THURSDAY, COSTS)
    etf.run_etf(tmp_path, store, market("2026-03-12"), THURSDAY + timedelta(days=1), COSTS)
    path = runner.folder(tmp_path, etf.RULE)
    rows = runner.read_log(path, "equity.jsonl")
    (path / "equity.jsonl").write_text("", encoding="utf-8")
    for row in rows:
        runner.append(
            path, "equity.jsonl", {**row, "equity": row["equity"] * (0.8 if row["bar"] > "2026-03-11" else 1)}
        )
    assert "DRIFT" in etf.etf_report(tmp_path, store, Costs())


def test_the_command_line_runs_reports_and_waits(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "make_client", lambda: market("2026-03-11"))
    monkeypatch.setattr(cli, "now", lambda: THURSDAY)
    assert lab(tmp_path, "paper", "run", "--account", "etf") == EXIT_OK
    assert "paper etf: decided holdings" in capsys.readouterr().out
    assert lab(tmp_path, "paper", "run", "--account", "etf") == EXIT_OK
    assert "paper etf: already decided today" in capsys.readouterr().out
    assert lab(tmp_path, "paper", "report", "--account", "etf") == EXIT_OK
    assert "Not enough days" in capsys.readouterr().out
    monkeypatch.setattr(cli, "make_client", lambda: market("2026-01-02"))
    monkeypatch.setattr(cli, "now", lambda: THURSDAY + timedelta(days=30))
    assert lab(tmp_path, "paper", "run", "--account", "etf") == cli.EXIT_OK  # a benign wait
    assert "paper etf: the price data is stale" in capsys.readouterr().out

    def broken(*_args):
        raise DataError("Yahoo is down")

    monkeypatch.setattr(etf, "refresh_prices", broken)
    other = tmp_path / "other"
    assert lab(other, "paper", "run", "--account", "etf") == cli.EXIT_WAITING
    assert "paper etf: Yahoo is down" in capsys.readouterr().out
