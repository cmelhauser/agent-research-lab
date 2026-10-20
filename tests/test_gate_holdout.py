"""The one-shot holdout of gate-trailing: verdict, text and the run-once command (synthetic data only)."""

import pandas as pd
import pytest
from conftest import lab
from test_gate import agents, features

from lab.data.store import Store
from lab.research import gate, gate_holdout

EXIT_OK, EXIT_NOT_PASSED, EXIT_ERROR = 0, 1, 2
START = pd.Timestamp("2021-06-01", tz="UTC")


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(gate, "TREES", 4)


def result_for(**changes):
    returns = agents(1000)
    base = gate_holdout.holdout_test(returns, features(returns), START)
    return base._replace(**changes)


def test_the_test_runs_the_gate_from_the_start_and_judges_four_conditions():
    result = result_for()
    assert result.frame.index.min() >= START
    assert list(result.frame.columns)[:3] == [gate.SWARM, gate.ALL, "btc+eth-ensemble"]
    assert result.vol_ratio > 0
    assert 0.0 <= result.p_better <= 1.0


def test_confirmation_needs_all_four_conditions():
    good = result_for(vol_ratio=0.7, drawdown_ok=True, sharpe_gate=1.2, sharpe_swarm=1.1, p_better=0.6)
    assert good.confirmed
    assert not good._replace(vol_ratio=0.95).confirmed
    assert not good._replace(drawdown_ok=False).confirmed
    assert not good._replace(sharpe_gate=1.0).confirmed
    assert not good._replace(p_better=0.3).confirmed


def test_the_text_states_each_outcome():
    good = result_for(vol_ratio=0.7, drawdown_ok=True, sharpe_gate=1.2, sharpe_swarm=1.1, p_better=0.6)
    assert "confirmed as a risk reducer" in gate_holdout.holdout_text(good)
    assert "is not confirmed" in gate_holdout.holdout_text(good._replace(vol_ratio=0.95))
    assert "## Sharpe by calendar year" in gate_holdout.holdout_text(good)


def test_the_command_runs_once(tmp_path, capsys, monkeypatch):
    returns = agents(1000)
    monkeypatch.setattr(gate_holdout, "HOLDOUT_START", START)
    monkeypatch.setattr(gate_holdout, "load", lambda _store, holdout: (returns, features(returns)))
    monkeypatch.setattr(gate_holdout, "store_for", lambda _root, _args: Store(tmp_path / "data"))
    assert lab(tmp_path, "research", "gate-holdout") == EXIT_ERROR  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "gate-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, EXIT_NOT_PASSED}
    capsys.readouterr()
    assert (tmp_path / gate_holdout.RESULTS).exists()
    records = (tmp_path / gate_holdout.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 1
    assert gate_holdout.STUDY in records[0]
    assert lab(tmp_path, "research", "gate-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
