"""The swarm account: member exposures, the replay with the floor-aware scale, the run and the report."""

import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient
from test_paper import closes, daily_frame

from lab.cli import EXIT_OK
from lab.data.store import Store
from lab.paper import cli, runner, sol, swarm
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY

NOW = datetime(2026, 10, 18, 10, 20, tzinfo=UTC)
KEY = ["product", "granularity", "event_time"]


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

    def write(**row):
        records.write_text(json.dumps({"candidate": "sol-trend", **row}) + "\n", encoding="utf-8")

    write(confirmed=True)
    assert "ensemble check failed" in swarm.sol_status(tmp_path)
    write(confirmed=True, ensemble_passes=True)
    assert "pre-registered change" in swarm.sol_status(tmp_path)
    write(confirmed=False)
    assert "failed its holdout" in swarm.sol_status(tmp_path)


def test_a_guard_that_fired_replaces_the_next_rows_return_and_charges_the_reentry():
    dates = pd.date_range("2026-01-01", periods=3)
    flat = pd.DataFrame({"a": [0.01, 0.01, 0.01], "b": [0.01, 0.01, 0.01]}, index=dates)
    plain = swarm.replay(flat)
    fired = swarm.replay(flat, guards={"2026-01-01": {"realised": -0.031, "cost": 0.0005}})
    assert not plain[1]["guard"]
    assert fired[1]["guard"]
    assert fired[1]["return"] == pytest.approx(-0.0315)
    assert fired[0]["return"] == plain[0]["return"]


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


def market(btc_price, eth_price):
    """A fake Coinbase: candles for any product (closed through 2026-10-17) and a ticker per product."""
    frame = daily_frame("2026-10-17", closes())

    def route(url, params):
        if url.endswith("/ticker"):
            return {"price": str(btc_price if "BTC" in url else eth_price)}
        start, end = pd.Timestamp(params["start"]), pd.Timestamp(params["end"])
        inside = frame[(frame["event_time"] >= start) & (frame["event_time"] < end)]
        return [
            [int(t.timestamp()), r.low, r.high, r.open, r.close, r.volume]
            for t, r in zip(inside["event_time"], inside.itertuples(), strict=True)
        ]

    return FakeClient(route), float(frame["close"].iloc[-1])


def guarded_world(tmp_path):
    seed_members(tmp_path)
    store = Store(tmp_path / "data")
    for dataset in (DAILY, ETH_DAILY):
        store.write(dataset, daily_frame("2026-10-17", closes()), KEY)
    assert swarm.run_swarm(tmp_path)[0] == "decided"
    return store


def test_the_guard_waits_for_a_decision_then_holds_or_flattens(tmp_path):
    store = guarded_world(tmp_path)
    client, last = market(1.0, 1.0)
    assert swarm.guard_check(tmp_path, store, client, datetime(2026, 10, 19, 1, 0, tzinfo=UTC)) == (
        "no decision for today to guard"
    )
    calm, _ = market(last, last)
    assert "guard ok" in swarm.guard_check(tmp_path, store, calm, NOW)
    crash, _ = market(last * 0.85, last * 0.85)
    assert "GUARD FIRED" in swarm.guard_check(tmp_path, store, crash, NOW)
    assert "already fired" in swarm.guard_check(tmp_path, store, crash, NOW)
    path = runner.folder(tmp_path, swarm.RULE)
    fired = runner.read_log(path, "guard.jsonl")[0]
    assert fired["realised"] < fired["estimated"] < -0.03
    assert runner.read_log(path, "decisions.jsonl")[-1]["book"] == {}
    assert "days the intraday guard fired" in swarm.swarm_report(tmp_path)


def test_the_cli_runs_guards_reports_and_the_challenge_view_includes_the_swarm(tmp_path, capsys, monkeypatch):
    guarded_world(tmp_path)
    _, last = market(1.0, 1.0)
    calm, _ = market(last, last)
    monkeypatch.setattr(cli, "make_client", lambda: calm)
    monkeypatch.setattr(cli, "now", lambda: NOW)
    assert lab(tmp_path, "paper", "--data-dir", str(tmp_path / "data"), "run", "--account", "swarm") == 0
    out = capsys.readouterr().out
    assert "already decided" in out
    assert "guard ok" in out
    monkeypatch.setattr(cli, "make_client", lambda: FakeClient(lambda u, p: {"nope": 1}))
    assert lab(tmp_path, "paper", "--data-dir", str(tmp_path / "data"), "run", "--account", "swarm") == 1
    assert "paper swarm guard:" in capsys.readouterr().out
    assert lab(tmp_path, "paper", "report", "--account", "swarm") == EXIT_OK
    out = capsys.readouterr().out
    assert "## Target book" in out
    assert "## Members without a vote" in out
    assert lab(tmp_path, "paper", "challenge", "--account", "swarm") == EXIT_OK
    assert "## swarm" in capsys.readouterr().out


def test_the_first_run_prints_the_book(tmp_path, capsys, monkeypatch):
    seed_members(tmp_path)
    store = Store(tmp_path / "data")
    for dataset in (DAILY, ETH_DAILY):
        store.write(dataset, daily_frame("2026-10-17", closes()), KEY)
    _, last = market(1.0, 1.0)
    monkeypatch.setattr(cli, "make_client", lambda: market(last, last)[0])
    monkeypatch.setattr(cli, "now", lambda: NOW)
    assert lab(tmp_path, "paper", "--data-dir", str(store.root), "run", "--account", "swarm") == EXIT_OK
    assert "paper swarm: scale" in capsys.readouterr().out
    assert sol.PRODUCT in swarm.PRODUCTS


def test_the_report_waits_for_two_days(tmp_path):
    assert "Not enough days yet" in swarm.swarm_report(tmp_path)
