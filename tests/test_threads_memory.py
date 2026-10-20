"""Threads (descriptive) and the memory swarm: votes, agreement, dissent, contexts, memory weights, report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_gate import NAMES, agents, features

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, gate, memory, threads


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(memory, "WARMUP", 100)
    monkeypatch.setattr(memory, "MIN_CONTEXT", 10)


def held_for(returns):
    """Positions that follow the sign of each agent's trailing return, plus one always-flat agent."""
    held = (returns.rolling(5).mean().shift(1) > 0).astype(float).fillna(0.0)
    held["flat"] = 0.0
    return held


def test_votes_agreement_and_threads_find_the_groups():
    returns = agents(500)
    v = threads.votes(held_for(returns))
    assert set(np.unique(v.to_numpy())) <= {0.0, 1.0}
    a = threads.agreement(v)
    assert np.allclose(np.diag(a), 1.0)
    assert (a.to_numpy() >= 0).all()
    ids = threads.threads(a, 3)
    assert len(ids) == len(v.columns)
    assert ids.max() < 3


def test_consensus_and_dissent_rows():
    returns = agents(500)
    v = threads.votes(held_for(returns))
    market = returns.mean(axis=1)
    rows = threads.consensus_rows(v, market, returns.mean(axis=1))
    assert sum(r[1] for r in rows) == len(v)  # every day lands in exactly one bucket
    everyone = pd.DataFrame({"a": 1.0, "b": 1.0}, index=market.index)
    assert len(threads.consensus_rows(everyone, market, market)) == 1  # empty buckets are left out
    dissent = threads.dissent_rows(v, market)
    assert [r[0] for r in dissent] == list(v.columns)
    flat = next(r for r in dissent if r[0] == "flat")
    assert flat[1] >= 0
    never = threads.dissent_rows(pd.DataFrame({"a": 1.0, "b": 1.0}, index=market.index), market)
    assert never[0][2] == 0
    assert never[0][3] == 0.0  # an agent that never dissents has no edge to report


def test_lead_lag_finds_a_lead_and_a_follower():
    rng = np.random.default_rng(3)
    base = pd.Series((rng.random(400) > 0.5).astype(float)).rolling(5).mean().round()
    v = pd.DataFrame(
        {"early": base.shift(-3).fillna(0.0), "late": base.shift(3).fillna(0.0), "mid": base.fillna(0.0)}
    )
    lags = threads.lead_lag(v)
    assert lags["early"] > lags["late"]
    assert threads.lead_lag(pd.DataFrame({"a": 0.0, "b": 0.0}, index=range(30)))["a"] == threads.LAGS[0]


def test_contexts_follow_trend_and_volatility_with_a_one_day_lag():
    returns = agents(500)
    x = features(returns)
    context = threads.contexts_from(x)
    assert set(context.unique()) <= set(threads.CONTEXTS)
    assert context.index.is_monotonic_increasing
    close = pd.Series(100 * np.exp(returns.mean(axis=1).cumsum().to_numpy()), index=returns.index)
    again = threads.contexts(close, returns.index)
    assert set(again.unique()) <= set(threads.CONTEXTS)
    counts, rows = threads.context_rows(returns, context)
    assert sum(c[1] for c in counts) == len(context)
    assert len(rows) == returns.shape[1]
    assert any(
        np.isnan(v)
        for v in threads.context_rows(returns.assign(alpha=0.0), context)[1][NAMES.index("alpha")][1:]
    )


def test_memory_weights_blend_equal_and_the_remembered_edge():
    flat = memory.memory_weights(np.zeros(4))
    assert flat == pytest.approx([0.25] * 4)
    tilted = memory.memory_weights(np.array([3.0, 0.0, 0.0, -3.0]))
    assert tilted.sum() == pytest.approx(1.0)
    assert tilted[0] > 0.25 > tilted[3]
    assert tilted.min() > memory.BLEND / 4 * 0.99  # never below its equal share times the blend


def test_the_memory_run_is_equal_at_first_causal_and_context_aware():
    returns = agents(500)
    context = threads.contexts_from(features(returns))
    for by_context in (False, True):
        weights = memory.run_memory(returns, context, by_context)
        n = returns.shape[1]
        assert weights.iloc[: memory.WARMUP].to_numpy() == pytest.approx(1.0 / n)
        assert weights.sum(axis=1).tolist() == pytest.approx([1.0] * len(weights))
        assert not np.allclose(weights.iloc[-1], 1.0 / n)
        cut = memory.run_memory(returns.iloc[:300], context, by_context)
        np.testing.assert_allclose(weights.iloc[:300], cut)
    local = memory.run_memory(returns, context, True)
    pooled = memory.run_memory(returns, context, False)
    assert not np.allclose(local.iloc[-1], pooled.iloc[-1])


def test_context_leaders_name_three_agents_per_context():
    returns = agents(500)
    context = threads.contexts_from(features(returns))
    weights = memory.run_memory(returns, context, True)
    rows = memory.context_leaders(weights, context)
    assert rows
    assert all(len(r[1].split(",")) == 3 for r in rows)


def test_the_reports_run_end_to_end(tmp_path, capsys, monkeypatch):
    returns = agents(700)
    held = held_for(returns)
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900, seed=3), [EVENT_TIME])
    monkeypatch.setattr(gate, "agent_returns", lambda _s: returns)
    monkeypatch.setattr(threads, "agent_book", lambda _s: (returns, held))
    for command, title in (("threads", "# Common threads"), ("memory", "# The memory swarm")):
        out = tmp_path / f"{command}.md"
        assert lab(tmp_path, "research", "--data-dir", str(store.root), command, "--out", str(out)) == EXIT_OK
        capsys.readouterr()
        assert title in out.read_text(encoding="utf-8")
    assert memory.memory_report(store, argparse.Namespace()).startswith("# The memory swarm")
    assert threads.threads_report(store, argparse.Namespace()).startswith("# Common threads")
