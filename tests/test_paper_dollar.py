"""The dollar-weak paper account: flag, daily decision, FRED refresh, report and launcher."""

from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient
from test_ensemble import macro_frame
from test_paper import NOW, closes, daily_frame, eth_frame, two_markets, with_next_day

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data import macro
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.errors import DataError
from lab.paper import cli, dollar, runner, shadow
from lab.research import classical, portfolio

COSTS = (5.0, 5.0)
TODAY = pd.Timestamp("2026-03-01", tz="UTC")


def index_frame(trend: str, n=200) -> pd.DataFrame:
    """A dollar index that has been falling (below its average) or rising, ending well before TODAY."""
    days = pd.date_range(end="2026-02-20", periods=n, freq="D", tz="UTC")
    value = np.linspace(120, 100, n) if trend == "falling" else np.linspace(100, 120, n)
    return pd.DataFrame(
        {EVENT_TIME: days, AVAILABLE_AT: days + pd.Timedelta(days=1), "series": dollar.SERIES, "value": value}
    )


def world(tmp_path, trend="falling"):
    store = Store(tmp_path / "data")
    btc = daily_frame("2026-02-27", closes())
    eth = eth_frame("2026-02-27", closes() * 0.5)
    store.write(classical.DAILY, btc, ["product", "granularity", EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, ["product", "granularity", EVENT_TIME])
    store.write(dollar.DATASET, index_frame(trend), macro.FRED_KEY)
    return tmp_path, store, btc, eth


def test_the_flag_is_on_while_the_dollar_is_falling_and_uses_only_published_values():
    flag, latest = dollar.dollar_flag(index_frame("falling"), TODAY)
    assert flag == 1.0
    assert latest == pd.Timestamp("2026-02-20", tz="UTC")
    assert dollar.dollar_flag(index_frame("rising"), TODAY)[0] == 0.0
    long_ago = pd.Timestamp("2025-06-01", tz="UTC")  # before the series' average is even defined
    assert dollar.dollar_flag(index_frame("falling"), long_ago)[0] == 0.0
    early = dollar.dollar_flag(index_frame("falling"), pd.Timestamp("2026-02-20", tz="UTC"))
    assert early[1] == pd.Timestamp("2026-02-19", tz="UTC")  # a value is usable only the day after


def test_first_run_trades_both_legs_when_the_flag_is_on_and_logs_it(tmp_path):
    root, store, btc, eth = world(tmp_path)
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    market = two_markets(btc2, eth2, 150.0, 75.0)
    result = dollar.run_dollar(root, store, market, NOW, dollar.Settings(COSTS))
    assert result.status == "decided"
    assert all(t > 0 for t in result.targets.values())
    assert len(result.fills) == 2
    path = runner.folder(root, dollar.RULE)
    row = runner.read_log(path, "equity.jsonl")[0]
    assert row["dollar_flag"] == 1.0
    assert row["dollar_latest"] == "2026-02-20"
    again = dollar.run_dollar(root, store, market, NOW + timedelta(hours=2), dollar.Settings(COSTS))
    assert again.status == "already decided today"


def test_a_rising_dollar_keeps_the_account_in_cash(tmp_path):
    root, store, btc, eth = world(tmp_path, "rising")
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    result = dollar.run_dollar(root, store, two_markets(btc2, eth2, 150.0, 75.0), NOW, dollar.Settings(COSTS))
    assert result.status == "decided"
    assert result.targets == {"BTC-USD": 0.0, "ETH-USD": 0.0}
    assert result.fills == []
    assert result.equity == pytest.approx(10_000.0)


def test_it_waits_when_yesterdays_candle_is_missing(tmp_path):
    root, store, btc, eth = world(tmp_path)
    result = dollar.run_dollar(root, store, two_markets(btc, eth, 150.0, 75.0), NOW, dollar.Settings(COSTS))
    assert result.status == "yesterday's BTC-USD candle is not available yet"
    assert shadow.load_state(runner.folder(root, dollar.RULE)) is None


def test_the_dollar_index_is_refreshed_only_with_a_key_and_failures_are_survived(
    tmp_path, monkeypatch, capsys
):
    root, store, btc, eth = world(tmp_path)
    calls = []

    def fake_fred(_client, series, key, start):
        calls.append((series, key, start))
        days = pd.date_range("2026-02-21", periods=3, freq="D", tz="UTC")
        return pd.DataFrame(
            {
                EVENT_TIME: days,
                AVAILABLE_AT: days + pd.Timedelta(days=1),
                "series": series,
                "value": [99.0, 98.5, 98.0],
            }
        )

    monkeypatch.setattr(macro, "fred_series", fake_fred)
    client = FakeClient(lambda url, params: {})
    dollar.refresh_dollar(store, client, "")
    assert not calls  # no key, nothing fetched
    dollar.refresh_dollar(store, client, "secret-key")
    assert calls[0][0] == dollar.SERIES
    assert calls[0][2] == "2026-01-21"  # 30 days before the last stored value
    assert store.read(dollar.DATASET)[EVENT_TIME].max() == pd.Timestamp("2026-02-23", tz="UTC")
    monkeypatch.setattr(macro, "fred_series", lambda *a: pd.DataFrame(columns=[EVENT_TIME]))
    dollar.refresh_dollar(store, client, "secret-key")  # an empty answer changes nothing

    def broken(*args):
        raise DataError("FRED is down")

    monkeypatch.setattr(macro, "fred_series", broken)
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    result = dollar.run_dollar(
        root, store, two_markets(btc2, eth2, 150.0, 75.0), NOW, dollar.Settings(COSTS, "secret-key")
    )
    assert result.status == "decided"
    out = capsys.readouterr().out
    assert "could not refresh the dollar index" in out
    assert "secret-key" not in out


def test_the_report_needs_two_days_then_flags_drift_and_ignores_dates_without_a_backtest(tmp_path):
    root, store, _, _ = world(tmp_path)
    assert "Not enough days" in dollar.dollar_report(root, store, Costs())
    # Long synthetic history so the rule's own backtest exists on the logged dates.
    big = Store(tmp_path / "big")
    for dataset, seed in ((classical.DAILY, 1), (portfolio.ETH_DAILY, 2)):
        frame = daily_frame("2021-01-01", closes(1200)).assign(product="X")
        frame["close"] = frame["close"] * (1 + seed / 10)
        big.write(dataset, frame, ["product", "granularity", EVENT_TIME])
    big.write(dollar.DATASET, macro_frame(1500), [EVENT_TIME])
    path = runner.folder(root, dollar.RULE)
    runner.save_state(
        path, shadow.ShadowState(dollar.RULE, "2020-10-20", 10_000.0, last_decision="2020-11-10")
    )
    for date, equity in (("2020-10-20", 10_000.0), ("2020-11-10", 6_000.0)):
        runner.append(
            path, "equity.jsonl", {"date": date, "equity": equity, "dollar_flag": 1.0, "dollar_latest": date}
        )
    assert "DRIFT" in dollar.dollar_report(root, big, Costs())
    other = runner.folder(root / "other", dollar.RULE)
    runner.save_state(
        other, shadow.ShadowState(dollar.RULE, "2030-01-01", 10_000.0, last_decision="2030-01-02")
    )
    for date in ("2030-01-01", "2030-01-02"):
        runner.append(
            other,
            "equity.jsonl",
            {"date": date, "equity": 9_000.0, "dollar_flag": 0.0, "dollar_latest": date},
        )
    text = dollar.dollar_report(root / "other", big, Costs())
    assert "tracking the backtest" in text
    assert "dollar flag today" in text


def test_the_command_line_runs_and_reports_the_dollar_account(tmp_path, monkeypatch, capsys):
    root, _, btc, eth = world(tmp_path)
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    monkeypatch.setattr(cli, "make_client", lambda: two_markets(btc2, eth2, 150.0, 75.0))
    monkeypatch.setattr(cli, "now", lambda: NOW)
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    assert lab(root, "paper", "run", "--account", "dollar") == EXIT_OK
    assert "paper dollar: decided target exposures" in capsys.readouterr().out
    assert lab(root, "paper", "run", "--account", "dollar") == EXIT_OK
    assert "paper dollar: already decided today" in capsys.readouterr().out
    assert lab(root, "paper", "report", "--account", "dollar") == EXIT_OK
    assert "Not enough days" in capsys.readouterr().out


def test_the_command_line_waits_when_a_candle_is_missing_or_the_ticker_is_junk(tmp_path, monkeypatch, capsys):
    root, _, btc, eth = world(tmp_path)
    monkeypatch.setattr(cli, "now", lambda: NOW)
    monkeypatch.setattr(cli, "make_client", lambda: two_markets(btc, eth, 150.0, 75.0))
    assert lab(root, "paper", "run", "--account", "dollar") == cli.EXIT_OK  # a benign wait
    assert "paper dollar: yesterday's BTC-USD candle is not available yet" in capsys.readouterr().out
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)

    def junk(url, params):
        return (
            {"nope": 1}
            if url.endswith("/ticker")
            else two_markets(btc2, eth2, 1.0, 1.0).get_json(url, params)
        )

    monkeypatch.setattr(cli, "make_client", lambda: FakeClient(junk))
    assert lab(root, "paper", "run", "--account", "dollar") == cli.EXIT_WAITING
    assert "paper dollar: coinbase ticker" in capsys.readouterr().out


def test_the_launcher_passes_the_key_from_the_keychain_without_printing_it():
    script = (Path(__file__).resolve().parents[1] / "scripts" / "paper.sh").read_text(encoding="utf-8")
    assert "security find-generic-password -s FRED_API_KEY -w" in script
    assert "paper run --account all" in script
    assert 'echo "$FRED' not in script
    assert "echo $FRED" not in script


def test_it_refuses_to_decide_on_a_stale_dollar_index(tmp_path):
    root, store, btc, eth = world(tmp_path)
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    stale_now = NOW + timedelta(days=dollar.MAX_STALE_DAYS + 10)  # the stored index ends long before
    result = dollar.run_dollar(
        root, store, two_markets(btc2, eth2, 150.0, 75.0), stale_now, dollar.Settings(COSTS)
    )
    assert "dollar index is stale" in result.status
    assert shadow.load_state(runner.folder(root, dollar.RULE)) is None
