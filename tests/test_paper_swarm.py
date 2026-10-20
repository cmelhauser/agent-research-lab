"""The swarm account: member exposures, the replay with the floor-aware scale, the run and the report."""

import json

import numpy as np
import pandas as pd
import pytest
from conftest import lab

from lab.cli import EXIT_OK
from lab.paper import cli, runner, swarm


def log(root, rule, rows):
    path = runner.folder(root, rule)
    for row in rows:
        runner.append(path, "equity.jsonl", row)


def seed_members(root, days=4, crash=False):
    dates = [(pd.Timestamp("2026-10-15") + pd.Timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    level = [10_000.0 * (1.01**i) for i in range(days)]
    if crash:
        level[-1] = level[0] * 0.9
    log(
        root,
        "sma100-voltarget",
        [{"date": d, "equity": e, "target": 1.0} for d, e in zip(dates, level, strict=True)],
    )
    for rule, key in (("btc-eth-ensemble", "targets"), ("dollar-weak", "targets")):
        log(
            root,
            rule,
            [{"date": d, "equity": 10_000.0, key: {"BTC-USD": 1.0, "ETH-USD": 0.5}} for d in dates],
        )
    log(
        root,
        "diversifier-etf",
        [{"date": d, "equity": 10_000.0, "weights": {"BIL": 0.5, "SPY": 0.5}} for d in dates],
    )


def test_member_exposures_per_account_shape():
    assert swarm.member_exposures("incumbent", {"target": 0.7}) == {"BTC-USD": 0.7}
    assert swarm.member_exposures("shadow", {"targets": {"BTC-USD": 1.0, "ETH-USD": 0.5}}) == {
        "BTC-USD": 0.5,
        "ETH-USD": 0.25,
    }
    assert swarm.member_exposures("etf", {"weights": {"BIL": 0.5, "SPY": 0.5}}) == {"SPY": 0.5}


def test_replay_shrinks_the_scale_as_equity_nears_the_floor():
    calm = pd.DataFrame(
        {"a": np.full(30, 0.001), "b": np.full(30, 0.001)}, index=pd.date_range("2026-01-01", periods=30)
    )
    assert all(r["scale"] > 0.999 for r in swarm.replay(calm))
    slump = pd.DataFrame(
        {"a": np.full(25, -0.01), "b": np.full(25, -0.01)}, index=pd.date_range("2026-01-01", periods=25)
    )
    rows = swarm.replay(slump)
    assert rows[-1]["scale"] < 1.0
    assert rows[-1]["floor_distance"] < rows[0]["floor_distance"]
    crash = pd.DataFrame({"a": [-0.08], "b": [-0.08]}, index=pd.date_range("2026-01-01", periods=1))
    assert swarm.replay(crash)[0]["cap_breach"]


def test_sol_status_follows_the_holdout_records(tmp_path):
    assert "not yet spent" in swarm.sol_status(tmp_path)
    records = tmp_path / swarm.HOLDOUT_RECORDS
    records.parent.mkdir(parents=True)
    records.write_text(json.dumps({"candidate": "sol-trend", "confirmed": True}) + "\n", encoding="utf-8")
    assert "no paper account" in swarm.sol_status(tmp_path)
    records.write_text(json.dumps({"candidate": "sol-trend", "confirmed": False}) + "\n", encoding="utf-8")
    assert "failed" in swarm.sol_status(tmp_path)


def test_the_run_waits_for_members_then_decides_once(tmp_path):
    assert swarm.run_swarm(tmp_path) == ("waiting for every member to log two days", None)
    seed_members(tmp_path)
    status, row = swarm.run_swarm(tmp_path)
    assert status == "decided"
    assert row["book"]["SPY"] == pytest.approx(0.5 / 4)
    assert row["book"]["BTC-USD"] == pytest.approx((1.0 + 0.5 + 0.5 + 0.0) / 4)
    assert "xrp-trend" in row["not_ready"]
    assert swarm.run_swarm(tmp_path) == ("already decided", None)
    assert len(runner.read_log(runner.folder(tmp_path, swarm.RULE), "equity.jsonl")) == 3


def test_the_cli_runs_reports_and_the_challenge_view_includes_the_swarm(tmp_path, capsys):
    seed_members(tmp_path, crash=True)
    assert cli.run_swarm(tmp_path, None) == EXIT_OK
    assert "paper swarm: scale" in capsys.readouterr().out
    assert cli.run_swarm(tmp_path, None) == EXIT_OK
    assert "already decided" in capsys.readouterr().out
    assert lab(tmp_path, "paper", "report", "--account", "swarm") == EXIT_OK
    out = capsys.readouterr().out
    assert "## Target book" in out
    assert "## Members without a vote" in out
    assert lab(tmp_path, "paper", "challenge", "--account", "swarm") == EXIT_OK
    assert "## swarm" in capsys.readouterr().out


def test_the_report_waits_for_two_days(tmp_path):
    assert "Not enough days yet" in swarm.swarm_report(tmp_path)
