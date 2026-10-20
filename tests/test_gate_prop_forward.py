"""The gate through the simulator and the forward test."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store
from test_gate import agents, features
from test_prop import with_hourly_and_funding
from test_threads_memory import held_for

from lab.cli import EXIT_OK
from lab.research import gate, gate_forward, gate_prop, prop, variants
from lab.research.allocator import FIRMS_FILE, load_firms


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(gate, "TREES", 4)


def world(tmp_path, days=1400):
    returns = agents(days)
    held = held_for(returns).drop(columns="flat")
    walk = gate.walk_forward("gate-trailing", returns, features(returns))
    store = with_hourly_and_funding(write_store(tmp_path))
    return store, returns, held, walk.weights


def test_swarm_weights_give_a_quarter_to_each_member_and_the_etf_sleeves():
    columns = pd.Index(["incumbent", "btc+eth-ensemble", "dollar-weak", *gate_prop.SLEEVES, "other"])
    weights = gate_prop.swarm_weights(columns, pd.RangeIndex(3))
    assert weights.sum(axis=1).tolist() == pytest.approx([1.0] * 3)
    assert weights["other"].sum() == 0.0
    assert weights["faber-4"].iloc[0] == pytest.approx(0.25 / 3)


def test_a_strategy_has_hourly_paths_a_higher_cost_and_an_unlevered_limit(tmp_path):
    store, returns, held, weights = world(tmp_path)
    strategy = gate_prop.make_strategy(store, "g", weights, returns, held)
    plain = gate.net_returns(weights, returns)
    assert len(strategy.paths.daily) == len(weights)
    assert strategy.paths.daily.sum() <= plain.to_numpy().sum() + 1e-9  # costs only subtract
    assert strategy.paths.per_side == pytest.approx(0.003)
    assert strategy.unlevered_limit > 0.99
    prop.check_paths(strategy.paths, "g")


def test_the_tables_cap_sizes_at_the_unlevered_limit(tmp_path, monkeypatch):
    store, returns, held, weights = world(tmp_path)
    strategy = gate_prop.make_strategy(store, "g", weights, returns, held)
    capped = strategy._replace(unlevered_limit=1.2)
    monkeypatch.setattr(gate_prop, "decision_family", lambda: prop.decision_family()[:2])
    weak, typical = gate_prop.strategy_rows(capped)
    assert [r[2] for r in weak] == [0.5, 1.0, 1.2, 1.2]
    assert typical
    firms = [f for f in load_firms(FIRMS_FILE) if f.name in gate_prop.FIRMS]
    rows = gate_prop.firm_rows(capped, firms)
    assert len(rows) == len(gate_prop.SIZES) * len(firms)
    short = capped._replace(paths=strategy.paths.window(np.arange(len(strategy.paths.daily)) < 200))
    assert not gate_prop.strategy_rows(short)[1]  # too few starts for the typical shape


def test_the_prop_report_runs_end_to_end(tmp_path, capsys, monkeypatch):
    store, returns, held, _weights = world(tmp_path)
    monkeypatch.setattr(gate_prop, "load", lambda _s, holdout=False: (returns, features(returns)))
    monkeypatch.setattr(gate_prop, "agent_book", lambda _s, cut=None, end=None: (returns, held))
    monkeypatch.setattr(gate_prop, "decision_family", lambda: prop.decision_family()[:2])
    out = tmp_path / "gp.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "gate-prop", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("# The gate through", "## Weak quartile", "## One typical shape", "## Value per attempt"):
        assert heading in text
    assert gate_prop.gate_prop_report(store, argparse.Namespace()).startswith("# The gate through")


def test_the_forward_frame_waits_for_days_after_the_start(monkeypatch):
    returns = agents(800)
    state = features(returns)
    assert gate_forward.forward_frame(returns, state).empty  # the data ends before 2026-10-01
    monkeypatch.setattr(gate_forward, "FORWARD_START", pd.Timestamp("2021-06-01", tz="UTC"))
    monkeypatch.setattr(variants, "REFIT", 40)
    frame = gate_forward.forward_frame(returns, state)
    assert list(frame.columns) == [gate.SWARM, gate.ALL, "btc+eth-ensemble", "gate-trailing", "thread-parity"]
    assert frame.index.min() >= gate_forward.FORWARD_START


def test_the_forward_text_has_three_states():
    day = pd.Timestamp("2026-09-30", tz="UTC")
    assert "Too few days" in gate_forward.forward_text(pd.DataFrame(), day)
    rng = np.random.default_rng(0)

    def frame(n):
        index = pd.date_range("2026-10-01", periods=n, freq="D", tz="UTC")
        return pd.DataFrame(
            {
                gate.SWARM: rng.normal(0.0005, 0.01, n),
                gate.ALL: rng.normal(0.0005, 0.01, n),
                "btc+eth-ensemble": rng.normal(0.0005, 0.01, n),
                "gate-trailing": rng.normal(0.001, 0.003, n),
                "thread-parity": rng.normal(0.0003, 0.002, n),
            },
            index=index,
        )

    progress = gate_forward.forward_text(frame(80), day)
    assert "progress note" in progress
    done = gate_forward.forward_text(frame(150), day)
    assert "holds" in done
    worse = frame(150)
    worse["gate-trailing"] = rng.normal(-0.001, 0.02, 150)
    assert "does not hold" in gate_forward.forward_text(worse, day)


def test_the_forward_report_runs_end_to_end(tmp_path, capsys, monkeypatch):
    returns = agents(800)
    state = features(returns)
    monkeypatch.setattr(gate_forward, "load", lambda _s, holdout=False: (returns, state))
    out = tmp_path / "f.md"
    assert lab(tmp_path, "research", "gate-forward", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    assert "Too few days" in out.read_text(encoding="utf-8")
