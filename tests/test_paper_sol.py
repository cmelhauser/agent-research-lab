"""The sol-trend observation account: decisions, waiting, tracking report and command line."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient
from test_paper import closes, daily_frame, market, with_yesterday

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import Store
from lab.paper import cli, runner, sol

NOW = datetime(2026, 3, 1, 0, 20, tzinfo=UTC)
KEY = ["product", "granularity", "event_time"]
COSTS = (5.0, 5.0)


@pytest.fixture
def world(tmp_path):
    store = Store(tmp_path / "data")
    frame = daily_frame("2026-02-27", closes())
    store.write(sol.DATASET, frame, KEY)
    return tmp_path, store, frame


def test_the_first_run_trades_once_a_day_and_logs_the_coin_balance(world):
    root, store, frame = world
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    result = sol.run_sol(root, store, market(full, 150.0), NOW, COSTS)
    assert result.status == "decided"
    assert 0.0 < result.target <= 1.0
    path = runner.folder(root, sol.RULE)
    assert runner.read_log(path, "equity.jsonl")[0]["coin"] > 0
    assert len(runner.read_log(path, "trades.jsonl")) == 1
    again = sol.run_sol(root, store, market(full, 150.0), NOW + timedelta(hours=3), COSTS)
    assert again.status == "already decided today"


def test_it_waits_when_yesterdays_candle_is_missing(world):
    root, store, frame = world
    assert sol.run_sol(root, store, market(frame, 150.0), NOW, COSTS).status == (
        "yesterday's candle is not available yet"
    )


def test_a_day_with_no_trade_logs_no_fill(world):
    root, store, frame = world
    crash = with_yesterday(frame, frame["close"].iloc[-1] * 0.3)
    result = sol.run_sol(root, store, market(crash, 150.0), NOW, COSTS)
    assert result.status == "decided"
    if result.fill is None:
        assert not runner.read_log(runner.folder(root, sol.RULE), "trades.jsonl")


def test_the_report_needs_two_days_then_tracks_the_backtest(world):
    root, store, frame = world
    costs = Costs(*COSTS)
    assert "Not enough days" in sol.sol_report(root, store, costs)
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    sol.run_sol(root, store, market(full, 150.0), NOW, COSTS)
    sol.run_sol(root, store, market(with_yesterday_again(full), 152.0), NOW + timedelta(days=1), COSTS)
    text = sol.sol_report(root, store, costs)
    assert "SOL buy and hold since start" in text
    assert "latest gap to backtest" in text


def with_yesterday_again(frame):
    row = daily_frame(
        "2026-03-01", np.append(frame["close"].to_numpy(), frame["close"].iloc[-1] * 1.01)
    ).iloc[[-1]]
    return pd.concat([frame, row], ignore_index=True)


def test_the_report_survives_logged_days_before_the_backtest_has_bars(world):
    root, store, _ = world
    path = runner.folder(root, sol.RULE)
    runner.save_state(path, runner.State(sol.RULE, "2010-01-01", 10_000.0, 10_000.0, 0.0))
    for day in ("2010-01-01", "2010-01-02"):
        runner.append(path, "equity.jsonl", {"date": day, "equity": 10_000.0, "price": 1.0, "target": 0.0})
    assert "largest gap to backtest" in sol.sol_report(root, store, Costs(*COSTS))


def test_the_command_line_runs_reports_and_waits(world, monkeypatch, capsys):
    root, store, frame = world
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    monkeypatch.setattr(cli, "make_client", lambda: market(full, 150.0))
    monkeypatch.setattr(cli, "now", lambda: NOW)
    args = ("paper", "--data-dir", str(store.root))
    assert lab(root, *args, "run", "--account", "sol") == EXIT_OK
    assert "paper sol: decided target exposure" in capsys.readouterr().out
    assert lab(root, *args, "run", "--account", "sol") == EXIT_OK
    assert "already decided today" in capsys.readouterr().out
    assert lab(root, *args, "report", "--account", "sol") == EXIT_OK
    assert "Not enough days" in capsys.readouterr().out
    monkeypatch.setattr(cli, "make_client", lambda: FakeClient(lambda u, p: {"nope": 1}))
    other = root / "other"
    assert lab(other, "paper", "--data-dir", str(store.root), "run", "--account", "sol") == 1
    assert "paper sol:" in capsys.readouterr().out
