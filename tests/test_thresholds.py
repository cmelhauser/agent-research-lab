"""Acceptance-bar simulations: the vectorised statistics match the real gate, and the studies behave."""

import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab

from lab.backtest import metrics
from lab.cli import EXIT_OK
from lab.research import threshold_report as report
from lab.research import thresholds as th

PER_YEAR = 2190.0


def study(bars=1500, reps=60, seed=3):
    return th.Study(bars, PER_YEAR, reps, seed)


def test_simulated_returns_have_the_requested_sharpe_and_scale():
    r = th.simulate(np.random.default_rng(0), (400, 4000), 2.0, PER_YEAR)
    assert r.std(axis=-1).mean() == pytest.approx(1.0, rel=0.03)
    assert (th.sharpe_vec(r).mean() * math.sqrt(PER_YEAR)) == pytest.approx(2.0, abs=0.15)


def test_vectorised_statistics_match_the_scalar_gate():
    rows = th.simulate(np.random.default_rng(1), (3, 2000), 1.5, PER_YEAR)
    for row in rows:
        series = pd.Series(row)
        assert th.sharpe_vec(row[None, :])[0] == pytest.approx(metrics.sharpe(series))
        assert th.psr_vec(row[None, :], 0.01)[0] == pytest.approx(metrics.probabilistic_sharpe(series, 0.01))
        assert th.dsr_vec(row[None, :], 170, 0.0005)[0] == pytest.approx(
            metrics.deflated_sharpe(series, 170, 0.0005)
        )
    assert th.expected_max_sharpe_vec(170, 0.0005) == pytest.approx(metrics.expected_max_sharpe(170, 0.0005))
    assert th.expected_max_sharpe_vec(1, np.array([0.1, 0.2])).tolist() == [0.0, 0.0]


def test_effective_trials():
    assert th.effective_trials(100, 0.0) == 100
    assert th.effective_trials(100, 1.0) == 1
    assert th.effective_trials(100, 0.5) == pytest.approx(50.5)


def test_power_rises_with_skill_and_falls_with_trials():
    s = study(reps=120)
    power = th.dsr_power(s, [0.0, 10.0], 170)
    assert power[0.0] < 0.05
    assert power[10.0] > 0.5
    assert th.power_at(s, 3.0, 1, 0.95) > th.power_at(s, 3.0, 170, 0.95)
    assert th.power_at(s, 3.0, 170, 0.5) >= th.power_at(s, 3.0, 170, 0.95)


def test_required_sharpe_grows_with_trials_and_shrinks_with_data():
    short, long = study(1500, 80), study(6000, 80)
    assert th.required_sharpe(short, 1) < th.required_sharpe(short, 170)
    assert th.required_sharpe(long, 170) < th.required_sharpe(short, 170)
    assert th.required_sharpe(study(200, 40), 170, top=0.5) == math.inf


def test_required_years():
    s = study(2000, 60)
    easy = th.required_years(s, 3.0, 10, 0.5)
    hard = th.required_years(s, 3.0, 170, 0.95)
    assert easy <= hard
    assert th.required_years(s, 0.0, 170, 0.95, max_years=1.5) == math.inf


def test_best_of_many_luck_is_deflated_away():
    s = study(1500, 60)
    dsrs = th.selection_dsrs(s, th.Search(40, 0.3), {"raw": 40, "none": 1})
    assert th.false_positive_rate(dsrs["raw"], 0.95) <= 0.05
    assert th.false_positive_rate(dsrs["none"], 0.95) > th.false_positive_rate(dsrs["raw"], 0.95)
    cut = th.calibrated_threshold(dsrs["raw"], 0.05)
    assert th.false_positive_rate(dsrs["raw"], cut) == pytest.approx(0.05, abs=0.05)


def bull_benchmark(bars=1600, seed=2):
    rng = np.random.default_rng(seed)
    return 0.0005 + 0.004 * rng.standard_normal(bars)


def test_fold_sharpes_shape():
    r = np.vstack([bull_benchmark(), bull_benchmark(seed=5)])
    assert th.fold_sharpes(r, 4).shape == (2, 4)


def test_the_fold_test_rewards_beta_not_skill():
    b = bull_benchmark()
    s = study(len(b), 200)
    neutral_unskilled = th.fold_pass_probability(s, b, th.Skill(0.0, 0.0))
    full_beta_unskilled = th.fold_pass_probability(s, b, th.Skill(1.0, 0.0))
    assert full_beta_unskilled > neutral_unskilled + 0.05
    assert th.fold_pass_probability(s, b, th.Skill(1.0, 3.0)) > full_beta_unskilled


def test_alternatives_to_the_fold_test():
    b = bull_benchmark()
    s = study(len(b), 200)
    assert th.positive_fold_probability(s, b, th.Skill(0.0, 3.0)) > th.positive_fold_probability(
        s, b, th.Skill(0.0, 0.0)
    )
    null = th.alpha_pass_probability(s, b, th.Skill(1.0, 0.0), 2.0)
    skilled = th.alpha_pass_probability(s, b, th.Skill(1.0, 3.0), 2.0)
    assert null < 0.1 < skilled
    stats = th.alpha_t_stats(np.array([0.001 + 0.5 * b + 0.001 * np.sin(np.arange(len(b)))]), b)
    assert stats[0] > 5  # an exact alpha with a little noise is overwhelmingly significant


def test_mean_correlation():
    rng = np.random.default_rng(0)
    base = rng.normal(size=(500, 1))
    matrix = np.hstack([base, base + 0.001 * rng.normal(size=(500, 1)), rng.normal(size=(500, 1))])
    assert 0.3 < report.mean_correlation(matrix) < 0.4  # one pair at ~1, two pairs at ~0


def test_report_end_to_end(research_store, tmp_path, capsys, monkeypatch):
    # The tables are exercised in full by the tests above; here only the wiring matters, so shrink the grids.
    monkeypatch.setattr(report, "YEARS", (0.5,))
    monkeypatch.setattr(report, "TRIAL_COUNTS", (1, 10))
    monkeypatch.setattr(report, "CORRELATIONS", (0.0,))
    monkeypatch.setattr(report, "TRUE_SHARPES", (2.0,))
    monkeypatch.setattr(report, "SKILLS", report.SKILLS[:2])
    monkeypatch.setattr(th, "required_sharpe", lambda *_a, **_k: 3.0)
    monkeypatch.setattr(th, "required_years", lambda *_a, **_k: 4.5)
    out = tmp_path / "t.md"
    code = lab(
        tmp_path,
        "research",
        "--data-dir",
        str(research_store.root),
        "thresholds",
        "--reps",
        "40",
        "--out",
        str(out),
    )
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in (
        "# Acceptance-bar simulations",
        "True Sharpe needed to pass",
        "Does best-of-N luck get through",
        "Power at the current cut-off",
        "Years of data for 80% power",
        "The fold test and alternatives",
    ):
        assert heading in text
