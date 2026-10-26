"""The `lab research thresholds` report: tables from the acceptance-bar simulations."""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from lab.backtest import baseline
from lab.backtest.engine import Costs, backtest
from lab.data.store import Store
from lab.research import dev, thresholds
from lab.research.report import markdown_table
from lab.research.split import VALIDATION_START

YEARS = (2.0, 3.75, 7.4)  # validation alone; validation plus the 2025-26 holdout; development plus validation
TRIAL_COUNTS = (1, 10, 102, 170)
CORRELATIONS = (0.0, 0.4, 0.9)
TRUE_SHARPES = (1.0, 1.5, 2.0, 3.0)
SKILLS = (
    thresholds.Skill(0.0, 0.0),
    thresholds.Skill(0.0, 1.0),
    thresholds.Skill(0.3, 0.0),
    thresholds.Skill(0.3, 1.0),
    thresholds.Skill(1.0, 0.0),
    thresholds.Skill(1.0, 1.0),
)
POOL = 170
CALIBRATION_RATE = 0.05


def mean_correlation(returns: np.ndarray) -> float:
    """Average pairwise correlation of the columns of a T x N return matrix."""
    corr = np.corrcoef(returns.T)
    n = corr.shape[0]
    return float((corr.sum() - n) / (n * (n - 1)))


def _benchmark(store: Store) -> tuple[np.ndarray, float]:
    """The benchmark's daily returns and its Sharpe on the development bars."""
    bars = dev.training_bars("4h", store)
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0)).returns
    per_year = float(pd.Timedelta(days=365) / bars["event_time"].diff().median())
    return held[held.index >= VALIDATION_START].to_numpy(), per_year


def _required_table(per_year: float, reps: int, seed: int) -> str:
    """The table of the Sharpe needed to clear the bar at each track-record length."""
    rows = []
    for years in YEARS:
        study = thresholds.Study(int(per_year * years), per_year, reps, seed)
        rows.append([f"{years:g} years", *(thresholds.required_sharpe(study, n) for n in TRIAL_COUNTS)])
    return markdown_table(["window", *(f"{n} independent trials" for n in TRIAL_COUNTS)], rows)


def _calibration(study: thresholds.Study) -> tuple[str, float]:
    """The calibration table and the cut it implies, from the study's simulations."""
    rows, cuts = [], []
    for rho in CORRELATIONS:
        trials = {"raw": float(POOL), "effective": thresholds.effective_trials(POOL, rho)}
        dsrs = thresholds.selection_dsrs(study, thresholds.Search(POOL, rho), trials)
        for rule, values in dsrs.items():
            cut = thresholds.calibrated_threshold(values, CALIBRATION_RATE)
            cuts.append(cut)
            rows.append([rho, rule, trials[rule], thresholds.false_positive_rate(values, 0.95), cut])
    columns = ["correlation", "trial count used", "trials", "false positives at 0.95", "cut-off for 5%"]
    return markdown_table(columns, rows), float(np.median(cuts))


def _power_table(study: thresholds.Study, cut: float, n_trials: float) -> str:
    """The table of detection power at each true Sharpe."""
    rows = [
        [s, thresholds.power_at(study, s, n_trials, 0.95), thresholds.power_at(study, s, n_trials, cut)]
        for s in TRUE_SHARPES
    ]
    return markdown_table(["true annual Sharpe", "pass at DSR 0.95", f"pass at DSR {cut:.2f}"], rows)


def _years_table(study: thresholds.Study, cut: float) -> str:
    """The table of years needed to detect each true Sharpe."""
    rows = []
    for sharpe in (1.0, 1.5, 2.0):
        for n in (10, 170):
            rows.append(
                [
                    sharpe,
                    n,
                    thresholds.required_years(study, sharpe, n, 0.95),
                    thresholds.required_years(study, sharpe, n, cut),
                ]
            )
    return markdown_table(
        ["true annual Sharpe", "independent trials", "years at DSR 0.95", f"years at DSR {cut:.2f}"], rows
    )


def _fold_table(study: thresholds.Study, benchmark: np.ndarray) -> str:
    """The table of fold-win shares for each skill level against the benchmark."""
    rows = []
    for skill in SKILLS:
        rows.append(
            [
                skill.beta,
                skill.alpha_sharpe,
                thresholds.fold_pass_probability(study, benchmark, skill),
                thresholds.positive_fold_probability(study, benchmark, skill),
                thresholds.alpha_pass_probability(study, benchmark, skill, 2.0),
                thresholds.alpha_pass_probability(study, benchmark, skill, 3.0),
            ]
        )
    columns = ["beta", "skill (Sharpe)", "beats BTC in 3 of 4 folds", "profitable in 3 of 4 folds"]
    return markdown_table([*columns, "alpha t >= 2", "alpha t >= 3"], rows)


def thresholds_report(store: Store, args: argparse.Namespace) -> str:
    """Simulate what the DSR and fold tests can detect, and what they let through."""
    benchmark, per_year = _benchmark(store)
    study = thresholds.Study(len(benchmark), per_year, args.reps, args.seed)
    _, matrix = baseline.run_variants(dev.training_bars("4h", store), Costs(), 135)[1:]
    rho = mean_correlation(matrix.to_numpy())
    calibration, cut = _calibration(study)
    n_eff = thresholds.effective_trials(POOL, rho)
    fold_study = thresholds.Study(len(benchmark), per_year, args.reps, args.seed)
    return "\n\n".join(
        [
            "# Acceptance-bar simulations",
            f"Generated by `lab research thresholds` ({args.reps} runs per cell, seed {args.seed}). "
            f"Returns are Student-t with {thresholds.DF} degrees of freedom; {len(benchmark)} four-hour bars "
            f"is the validation period (2023-2024). The 27 baseline variants have a mean pairwise "
            f"correlation of {rho:.2f}, so {POOL} trials behave like about {n_eff:.0f} independent ones.",
            "## True Sharpe needed to pass the Deflated Sharpe gate (DSR >= 0.95) 80% of the time",
            _required_table(per_year, max(args.reps // 2, 50), args.seed),
            "## Does best-of-N luck get through? Skill-free strategies, best of 170 picked",
            calibration,
            f"## Power at the current cut-off and at the calibrated one ({POOL} trials, 2 years)",
            _power_table(study, cut, n_eff),
            "## Years of data for 80% power",
            _years_table(thresholds.Study(len(benchmark), per_year, max(args.reps // 3, 50), args.seed), cut),
            "## The fold test and alternatives (2 years, real BTC path)",
            "Each row is a simulated strategy that earns `beta` times BTC plus independent skill at 20% "
            "annual volatility.",
            _fold_table(fold_study, benchmark),
        ]
    )
