"""Append-only ledger replay and status rules."""

import json

import pytest

from lab.errors import LabError
from lab.ledger import Ledger, run_env


def test_run_env(monkeypatch):
    assert run_env() == "local"
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    assert run_env() == "cloud"
    monkeypatch.setenv("LAB_ENV", "ci")
    assert run_env() == "ci"


def test_empty_ledger(agent_dir):
    state = Ledger(agent_dir).state()
    assert state.status == "draft"
    assert state.trial_count == 0
    assert state.latest_eval is None


def test_replay(agent_dir, monkeypatch):
    monkeypatch.setenv("LAB_ACTOR", "evaluator")
    ledger = Ledger(agent_dir)
    ledger.ensure_registered(parent="base")
    ledger.ensure_registered(parent="ignored")
    ledger.append("evals_locked", sha256="abc")
    ledger.append("eval", passed=False)
    ledger.append("eval", passed=True)
    ledger.append("note", text="unknown record types are kept as events")
    ledger.set_status("candidate")

    state = ledger.state()
    assert state.parent == "base"
    assert state.evals_sha256 == "abc"
    assert state.trial_count == 2
    assert state.latest_eval["passed"] is True
    assert state.status == "candidate"
    assert len(state.events) == 6
    first = json.loads(ledger.path.read_text().splitlines()[0])
    assert first["actor"] == "evaluator"
    assert first["env"] == "local"


def test_replay_sorts_by_timestamp(agent_dir):
    # A union merge can interleave lines out of order.
    (agent_dir / "ledger.jsonl").write_text(
        '{"ts": "2026-01-02", "type": "status", "status": "candidate"}\n'
        "\n"
        '{"ts": "2026-01-01", "type": "status", "status": "training"}\n'
    )
    assert Ledger(agent_dir).state().status == "candidate"


def test_corrupt_line(agent_dir):
    (agent_dir / "ledger.jsonl").write_text("{not json\n")
    with pytest.raises(LabError, match="corrupt ledger line"):
        Ledger(agent_dir).state()


def test_status_rules(agent_dir):
    ledger = Ledger(agent_dir)
    with pytest.raises(LabError, match="unknown status"):
        ledger.set_status("shipped")
    with pytest.raises(LabError, match="cannot go from draft to deployed"):
        ledger.set_status("deployed")
