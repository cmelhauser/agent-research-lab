"""The mock-evaluation view of the paper accounts."""

import numpy as np
import pandas as pd
import pytest
from conftest import lab

from lab.cli import EXIT_OK
from lab.paper import challenge, cli, runner


def log_equity(root, rule, values, start="2026-10-15"):
    path = runner.folder(root, rule)
    for i, value in enumerate(values):
        day = (pd.Timestamp(start) + pd.Timedelta(days=i)).strftime("%Y-%m-%d")
        runner.append(path, "equity.jsonl", {"date": day, "equity": value})


def test_logged_returns_need_two_rows(tmp_path):
    path = runner.folder(tmp_path, "x")
    assert challenge.logged_returns(path).empty
    log_equity(tmp_path, "x", [10_000.0, 10_100.0, 9_999.0])
    returns = challenge.logged_returns(path)
    assert len(returns) == 2
    assert returns.iloc[0] == pytest.approx(0.01)


def test_cells_pass_fail_or_stay_open():
    climb = pd.Series(np.full(40, 0.01))
    cells = challenge.evaluate(climb, challenge.decision_family()[:4])
    assert {c.outcome for c in cells} <= {"passed", "open"}
    crash = pd.Series([0.01, -0.06, 0.0])
    cells = challenge.evaluate(crash, challenge.decision_family()[:4])
    assert all(c.outcome == "failed" for c in cells)
    assert "caps" in challenge.failed_reasons(cells)
    assert challenge.failed_reasons([]) == "none"


def test_view_summarises_the_path():
    returns = pd.Series([0.01, -0.02, 0.009])
    account = challenge.view("x", returns)
    assert account.days == 3
    assert account.qualifying_days == 2
    assert account.worst_day == -0.02
    assert account.drawdown > 0
    assert len(account.cells) == 32
    empty = challenge.view("x", pd.Series(dtype=float))
    assert "Not enough days" in challenge.account_text(empty)


def test_the_command_reports_every_account(tmp_path, capsys):
    log_equity(tmp_path, "sma100-voltarget", [10_000.0, 10_050.0, 10_020.0])
    assert lab(tmp_path, "paper", "challenge", "--account", "all") == EXIT_OK
    out = capsys.readouterr().out
    assert "# Mock evaluations" in out
    assert "## sma100+voltarget" in out
    assert "cells passed / failed / open (of 32)" in out
    assert "## btc+eth-ensemble" in out
    assert "Not enough days logged yet" in out
    assert lab(tmp_path, "paper", "challenge") == cli.EXIT_OK
