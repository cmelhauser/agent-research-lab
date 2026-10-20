"""The gate: state features, clusters, models, walk-forward weights, costs, placebo and the report."""

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, gate
from lab.research.split import HOLDOUT_START

NAMES = ("incumbent", "btc+eth-ensemble", "dollar-weak", *gate.SLEEVES, "alpha", "beta")


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(gate, "TREES", 4)
    monkeypatch.setattr(gate, "PLACEBOS", 20)


def agents(n=700, seed=0):
    """Two groups of agents driven by two factors, so there are clusters to find."""
    rng = np.random.default_rng(seed)
    index = pd.date_range("2019-06-01", periods=n, freq="D", tz="UTC")
    up, down = rng.normal(0.0008, 0.01, n), rng.normal(0.0002, 0.01, n)
    columns = {name: (up if i % 2 == 0 else down) + rng.normal(0, 0.003, n) for i, name in enumerate(NAMES)}
    return pd.DataFrame(columns, index=index)


def features(returns):
    close = pd.Series(100 * np.exp(returns.mean(axis=1).cumsum().to_numpy()), index=returns.index)
    return gate.state_features(close, returns.mean(axis=1))


def test_state_features_are_causal():
    returns = agents()
    full = features(returns)
    cut = features(returns.iloc[:400])
    pd.testing.assert_frame_equal(full.iloc[:400], cut)
    assert list(full.columns) == ["ret20", "ret60", "vol20", "vol_ratio", "drawdown", "mix20"]
    assert full.iloc[:20].isna().all().any()


def test_clusters_split_the_two_factor_groups_and_tolerate_flat_columns():
    returns = agents()
    labels = gate.cluster_labels(returns.iloc[:500], 2)
    even, odd = labels[::2], labels[1::2]
    assert len(set(even)) == 1
    assert len(set(odd)) == 1
    assert even[0] != odd[0]
    flat = returns.assign(alpha=0.0)
    assert set(gate.cluster_labels(flat.iloc[:500])) <= set(range(gate.CLUSTERS))
    frame = gate.cluster_frame(returns, labels)
    assert frame.shape == (len(returns), 2)
    assert frame[0].iloc[3] == pytest.approx(returns.loc[:, labels == 0].iloc[3].mean())


def test_ridge_and_stumps_learn_a_simple_relation():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(400, 3))
    y = 2.0 * x[:, 0] + rng.normal(0, 0.1, 400)
    ridge = gate.fit_ridge(x, y)
    assert np.corrcoef(ridge(x), y)[0, 1] > 0.95
    step = np.where(x[:, 1] > 0, 1.0, -1.0)
    stumps = gate.fit_stumps(x, step)
    assert np.corrcoef(stumps(x), step)[0, 1] > 0.7
    constant = gate.fit_stumps(np.zeros((50, 2)), np.ones(50))  # nothing to split on: the mean
    assert constant(np.zeros((2, 2))) == pytest.approx([1.0, 1.0])


def test_cluster_weights_blend_equal_and_positive_scores():
    scores = pd.DataFrame({0: [1.0, -1.0, np.nan], 1: [3.0, -2.0, 2.0]})
    weights = gate.cluster_weights(scores)
    assert weights.sum(axis=1).tolist() == pytest.approx([1.0, 1.0, 1.0])
    assert weights.iloc[0, 1] == pytest.approx(0.5 * 0.5 + 0.5 * 0.75)
    assert weights.iloc[1].tolist() == pytest.approx([0.5, 0.5])  # no positive score: equal
    assert weights.iloc[2, 1] == pytest.approx(0.5 * 0.5 + 0.5 * 1.0)  # a missing score counts as zero


@pytest.mark.parametrize("variant", gate.VARIANTS)
def test_walk_forward_weights_sum_to_one_and_use_only_the_past(variant):
    returns = agents()
    x = features(returns)
    walk = gate.walk_forward(variant, returns, x)
    assert walk.weights.index.min() >= gate.EVAL_START
    assert walk.weights.sum(axis=1).tolist() == pytest.approx([1.0] * len(walk.weights))
    assert len(walk.labels) == returns.shape[1]
    cut = gate.walk_forward(variant, returns.iloc[:560], x.iloc[:560])
    shared = cut.weights.index
    np.testing.assert_allclose(walk.weights.loc[shared].iloc[:40], cut.weights.iloc[:40])  # the first block
    rewritten = returns.copy()
    rewritten.iloc[560:] = np.random.default_rng(9).normal(0, 0.05, rewritten.iloc[560:].shape)
    again = gate.walk_forward(variant, rewritten, features(rewritten))
    np.testing.assert_allclose(walk.weights.iloc[:80], again.weights.iloc[:80], atol=1e-9)


def test_costs_follow_the_change_in_weights_and_the_placebo_is_a_probability():
    returns = agents(300)
    equal = pd.DataFrame(1.0 / returns.shape[1], index=returns.index[100:], columns=returns.columns)
    plain = gate.net_returns(equal, returns)
    assert plain.iloc[0] == pytest.approx(returns.loc[equal.index[0]].mean())  # no cost from equal weights
    swung = equal.copy()
    swung.iloc[1:2, 0] += 0.2
    swung.iloc[1:2, 1] -= 0.2
    cost = gate.net_returns(swung, returns).iloc[1] - (swung.iloc[1] * returns.loc[swung.index[1]]).sum()
    assert cost == pytest.approx(-gate.COST * 0.4)
    for rolled in (False, True):
        p = gate.placebo_p(swung, returns, 0.0, draws=10, rolled=rolled)
        assert 0.0 < p <= 1.0


def test_baselines_and_the_trust_rule():
    returns = agents()
    base = gate.baselines(returns)
    assert list(base.columns) == [gate.SWARM, gate.ALL, "btc+eth-ensemble"]
    assert base.index.min() >= gate.EVAL_START
    yes = SimpleNamespace(verdict=SimpleNamespace(qualifies=True), risk_reducer=False)
    reducer = SimpleNamespace(verdict=SimpleNamespace(qualifies=False), risk_reducer=True)
    no = SimpleNamespace(verdict=SimpleNamespace(qualifies=False), risk_reducer=False)
    assert gate.earns_trust(yes, 1.2, 1.0, 0.01)
    assert gate.earns_trust(reducer, 1.2, 1.0, 0.05)
    assert not gate.earns_trust(no, 1.2, 1.0, 0.01)
    assert not gate.earns_trust(yes, 0.9, 1.0, 0.01)  # does not beat every agent equal
    assert not gate.earns_trust(yes, 1.2, 1.0, 0.2)  # placebo does not reject


def test_the_report_runs_end_to_end(tmp_path, capsys, monkeypatch):
    returns = agents()
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900, seed=3), [EVENT_TIME])
    monkeypatch.setattr(gate, "agent_returns", lambda _store: returns)
    out = tmp_path / "g.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "gate", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("# The gate", "## Against the current swarm", "## The clusters at the last refit"):
        assert heading in text
    assert "Earns the swarm's trust" in text or "No variant earns" in text
    assert gate.gate_report(store, argparse.Namespace()).startswith("# The gate")


def test_load_cuts_the_state_features_at_the_holdout_unless_asked(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(2900, seed=3), [EVENT_TIME])  # 2018-01 to 2025-12
    seen = {}
    wide = agents(2600)  # 2019-06 to 2026-07

    def fake(_store, cut=None, end=HOLDOUT_START):
        seen["cut"], seen["end"] = cut, end
        return wide

    monkeypatch.setattr(gate, "agent_returns", fake)
    returns, state = gate.load(store, holdout=True)
    assert seen["end"] is None
    assert seen["cut"]("frame") == "frame"  # the identity: nothing is cut
    assert state.index.equals(returns.index)
    assert state["ret20"].dropna().index.max() > pd.Timestamp("2025-01-01", tz="UTC")
    gate.load(store)
    assert seen["end"] == HOLDOUT_START
    assert seen["cut"] is None
