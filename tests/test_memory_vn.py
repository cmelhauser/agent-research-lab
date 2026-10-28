"""The volatility-normalised memory: the trailing scale, its effect on the memory, and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from test_classical import prices
from test_gate import agents, features
from test_threads_memory import held_for

from lab.data.store import EVENT_TIME, Store
from lab.research import classical, gate, memory, memory_vn, threads

START = pd.Timestamp("2020-06-01", tz="UTC")


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", START)
    monkeypatch.setattr(memory_vn, "EVAL_START", START)
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(memory, "WARMUP", 100)
    monkeypatch.setattr(memory, "MIN_CONTEXT", 10)


def test_the_scale_uses_only_earlier_days_and_waits_for_twenty():
    returns = agents(300)
    scale = memory_vn.trailing_scale(returns)
    assert scale.iloc[: memory_vn.SCALE_MIN].isna().all().all()
    assert scale.iloc[100].iloc[0] == pytest.approx(returns.iloc[40:100, 0].std())
    changed = returns.copy()
    changed.iloc[150] += 0.5  # a shock on day 150 must not move that day's scale
    assert memory_vn.trailing_scale(changed).iloc[150].tolist() == scale.iloc[150].tolist()


def test_normalised_gains_change_the_weights_and_stay_causal():
    returns = agents(500)
    context = threads.contexts_from(features(returns))
    scale = memory_vn.trailing_scale(returns)
    plain = memory.run_memory(returns, context, False)
    normalised = memory.run_memory(returns, context, False, scale)
    assert not np.allclose(plain.iloc[-1], normalised.iloc[-1])
    assert normalised.sum(axis=1).tolist() == pytest.approx([1.0] * len(normalised))
    cut = memory.run_memory(returns.iloc[:300], context, False, scale.iloc[:300])
    np.testing.assert_allclose(normalised.iloc[:300], cut)


def test_the_report_runs_and_names_a_qualifying_variant(tmp_path, monkeypatch):
    returns = agents(700)
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900, seed=3), [EVENT_TIME])
    monkeypatch.setattr(gate, "agent_returns", lambda _s: returns)
    monkeypatch.setattr(threads, "agent_book", lambda _s: (returns, held_for(returns)))
    text = memory_vn.memory_vn_report(store, argparse.Namespace())
    assert text.startswith("# The memory swarm with normalised gains")
    assert "memory-context-vn" in text
    real = memory_vn.judge_all
    monkeypatch.setattr(
        memory_vn,
        "judge_all",
        lambda frame, names, n, base: [j._replace(risk_reducer=True) for j in real(frame, names, n, base)],
    )
    assert "Meets the rule against `gate-trailing`" in memory_vn.memory_vn_report(store, argparse.Namespace())
