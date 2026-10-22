"""The attempt-level study: staged scoring, policies, bootstrap and the report (synthetic paths)."""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store
from test_gate import agents, features
from test_prop import with_hourly_and_funding
from test_threads_memory import held_for

from lab.cli import EXIT_OK
from lab.data.store import Store
from lab.research import attempt, gate, prop
from lab.research.allocator import FIRMS_FILE, load_firms
from lab.research.gate_prop import Strategy

DAYS = 700
FIRM = next(f for f in load_firms(FIRMS_FILE) if f.name == "HyroTrader")


def paths(seed=0, drift=0.002, vol=0.01, days=DAYS):
    rng = np.random.default_rng(seed)
    daily = rng.normal(drift, vol, days)
    return prop.Paths.from_daily(daily, worst=daily - 0.005, funding=np.full(days, 0.0001), per_side=0.003)


def test_staged_scoring_equals_the_single_strategy_score_when_both_stages_match():
    p = paths()
    spec = attempt.to_cell(FIRM)
    plain = prop.score_rules(p, spec, attempt.BOTH)
    staged = attempt.score_staged(p, p, spec)
    assert staged is not None
    assert plain is not None
    assert staged.p_pass == pytest.approx(plain.p_pass)
    assert staged.p_survive == pytest.approx(plain.p_survive)
    calm = attempt.score_staged(p, paths(1, 0.0, 0.002), spec)
    assert calm is not None
    assert calm.p_pass == pytest.approx(
        plain.p_pass
    )  # the challenge is the same; only the funded year differs


def test_a_start_mask_removes_starts_and_too_few_starts_gives_nothing():
    days = 1000
    p = paths(days=days)
    spec = attempt.to_cell(FIRM)
    half = (np.arange(days) // 14) % 2 == 0
    full = attempt.score_staged(p, p, spec, allowed=np.ones(days, bool))
    some = attempt.score_staged(p, p, spec, allowed=half)
    assert full is not None
    assert some is not None
    assert some.starts < full.starts
    assert attempt.score_staged(p, p, spec, allowed=np.zeros(days, bool)) is None
    assert attempt.score_staged(paths(days=300), paths(days=300), spec) is None


def test_policy_value_uses_the_funded_strategy_for_income_and_handles_nothing_to_score():
    good = attempt.Policy("good", paths(), paths())
    pass_p, survive, income, value = attempt.policy_value(FIRM, good, np.ones(DAYS, bool))
    assert 0.0 <= pass_p <= 1.0
    assert 0.0 <= survive <= 1.0
    assert math.isfinite(income)
    assert math.isfinite(value)
    short = attempt.Policy("short", paths(days=300), paths(days=300))
    assert all(math.isnan(v) for v in attempt.policy_value(FIRM, short))
    flat = attempt.Policy("flat", paths(drift=0.0, vol=0.0001), paths(drift=0.0, vol=0.0001))
    assert all(math.isnan(v) for v in attempt.policy_value(FIRM, flat))  # never passes: no survival to report
    timed = attempt.Policy("timed", paths(), paths(), True)
    assert all(math.isnan(v) for v in attempt.policy_value(FIRM, timed, np.zeros(DAYS, bool)))


def test_resampling_keeps_days_together_and_blocks_are_circular():
    p = paths()
    rng = np.random.default_rng(3)
    index = attempt.block_index(DAYS, rng)
    assert len(index) == DAYS
    assert index.min() >= 0
    assert index.max() < DAYS
    moved = attempt.resample(p, index)
    assert np.array_equal(moved.daily, p.daily[index])
    assert np.array_equal(moved.lows, p.lows[index])
    assert moved.per_side == p.per_side


def test_bootstrap_values_are_paired_across_policies():
    a, b = attempt.Policy("a", paths(), paths()), attempt.Policy("b", paths(), paths())
    out = attempt.bootstrap_values(FIRM, [a, b], np.ones(DAYS, bool), resamples=4)
    assert set(out) == {"a", "b"}
    assert all(len(v) == 4 for v in out.values())
    same = attempt.bootstrap_values(FIRM, [a, a._replace(name="a2")], np.ones(DAYS, bool), resamples=3)
    np.testing.assert_allclose(same["a"], same["a2"])


def test_contexts_of_the_start_days_cover_every_context():
    labels = pd.Series(np.resize(np.array(attempt.CONTEXTS), DAYS))
    rows = attempt.start_contexts(attempt.Policy("a", paths(), paths()), FIRM, labels)
    assert [r[0] for r in rows] == list(attempt.CONTEXTS)
    assert sum(r[1] for r in rows) > 0
    only_up = pd.Series([attempt.CONTEXTS[0]] * DAYS)
    rows = attempt.start_contexts(attempt.Policy("a", paths(), paths()), FIRM, only_up)
    assert math.isnan(rows[1][2])  # a context with no starts has no rate


def test_the_adoption_rule_needs_both_conditions_at_every_firm():
    values = {
        "h": {"p": np.array([5.0, 5.0, 5.0, 5.0, 0.0]), "base": np.zeros(5)},
        "v": {"p": np.full(5, 3.0), "base": np.zeros(5)},
    }
    points = {"h": {"p": 150.0, "base": 0.0}, "v": {"p": 150.0, "base": 0.0}}
    best = {"h": "base", "v": "base"}
    assert attempt.adopted("p", values, points, best)
    assert not attempt.adopted("p", values, {**points, "v": {"p": 50.0, "base": 0.0}}, best)  # gain too small
    values["v"]["p"] = np.array([1.0, -1.0, -1.0, -1.0, -1.0])
    assert not attempt.adopted("p", values, points, best)  # beats the baseline too rarely
    own = {"h": "other", "v": "base"}  # each firm is held to its own best baseline
    values["v"]["p"] = np.full(5, 3.0)
    values["h"]["other"] = np.full(5, 99.0)
    assert not attempt.adopted("p", values, {**points, "h": {"p": 150.0, "base": 0.0, "other": 90.0}}, own)


def strategies():
    return {
        attempt.GATE: Strategy(attempt.GATE, paths(1, 0.0012, 0.004), 2.1),
        attempt.SWARM: Strategy(attempt.SWARM, paths(2, 0.002, 0.01), 1.3),
    }


def test_policies_cover_three_baselines_and_six_stage_combinations_capped_at_the_limit():
    baselines, staged = attempt.build_policies(strategies())
    assert len(baselines) == 3
    assert len(staged) == 6
    assert {p.name for p in staged} == {
        f"{c} then gate at {s:.1f}" for c in ("swarm-4 at its limit", "gate at 2.0") for s in (1.0, 1.5, 2.0)
    }
    capped = baselines[2].challenge.daily / strategies()[attempt.GATE].paths.daily
    assert np.allclose(capped, 2.0)
    assert attempt.best_of(["x", "y"], {"x": math.nan, "y": -5.0}) == "y"
    assert attempt.best_baselines({"f": {"x": 1.0, "y": 2.0}}, ["x", "y"]) == {"f": "y"}


real_policies = attempt.build_policies


def small_study(monkeypatch):
    """One baseline and one stage policy at one firm, two resamples: the structure without the cost."""
    labels = pd.Series(np.resize(np.array(attempt.CONTEXTS), DAYS))
    monkeypatch.setattr(attempt, "strategies_for", lambda _store: (strategies(), labels))
    monkeypatch.setattr(attempt, "RESAMPLES", 2)
    monkeypatch.setattr(attempt, "FIRMS", ("HyroTrader",))

    def policies(found):
        baselines, staged = real_policies(found)
        return baselines[:1], staged[:1]

    monkeypatch.setattr(attempt, "build_policies", policies)


def test_the_study_and_report_run_end_to_end(tmp_path, capsys, monkeypatch):
    small_study(monkeypatch)
    study = attempt.run_study(Store(tmp_path / "data"))
    assert len(study.rows) == 3  # one baseline, one stage policy and the timed variant
    assert set(study.best) == {"HyroTrader"}
    text = attempt.attempt_text(study)
    for heading in ("# Optimising the attempt", "## Bootstrap", "## Pass rate of the first baseline"):
        assert heading in text
    out = tmp_path / "a.md"
    store = Store(tmp_path / "data")
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "attempt", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    assert out.read_text(encoding="utf-8").startswith("# Optimising the attempt")
    assert attempt.attempt_report(store, argparse.Namespace()).startswith("# Optimising the attempt")


def test_strategies_are_built_from_the_pool_with_labels_on_their_calendar(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(gate, "TREES", 4)
    returns = agents(1400)
    held = held_for(returns).drop(columns="flat")
    store = with_hourly_and_funding(write_store(tmp_path))
    monkeypatch.setattr(attempt, "load", lambda _s, holdout=False: (returns, features(returns)))
    monkeypatch.setattr(attempt, "agent_book", lambda _s, cut=None, end=None: (returns, held))
    found, labels = attempt.strategies_for(store)
    assert set(found) == {attempt.GATE, attempt.SWARM}
    assert len(labels) == len(found[attempt.GATE].paths.daily)
    assert set(labels.unique()) <= {*attempt.CONTEXTS, "unknown"}
