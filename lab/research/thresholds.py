"""Monte Carlo study of the acceptance bar: what can it detect, and what does it let through?

Every simulation uses fat-tailed (Student-t) returns and the same Deflated
Sharpe code path as the real gate, vectorised so thousands of runs are cheap.
Nothing here touches real strategies except `benchmark`, the buy-and-hold
returns that the fold test compares against.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise
from typing import NamedTuple

import numpy as np
from scipy import stats as sps

from lab.backtest.metrics import EULER_GAMMA

DF = 4  # tail thickness of simulated returns
DSR_REQUIRED = 0.95
POWER = 0.8


class Study(NamedTuple):
    """Shared settings of a simulation."""

    bars: int
    per_year: float
    reps: int
    seed: int = 1

    @property
    def rng(self) -> np.random.Generator:
        """A fresh generator, so each table is reproducible on its own."""
        return np.random.default_rng(self.seed)


def simulate(rng: np.random.Generator, shape: tuple[int, ...], annual_sharpe: float, per_year: float):
    """Unit-variance fat-tailed returns whose true annual Sharpe is `annual_sharpe`."""
    noise = rng.standard_t(DF, size=shape) / math.sqrt(DF / (DF - 2))
    return noise + annual_sharpe / math.sqrt(per_year)


def sharpe_vec(returns: np.ndarray) -> np.ndarray:
    """Per-period Sharpe of each row."""
    std = returns.std(axis=-1, ddof=1)
    return np.divide(returns.mean(axis=-1), std, out=np.zeros_like(std), where=std > 0)


def psr_vec(returns: np.ndarray, benchmark: np.ndarray | float) -> np.ndarray:
    """Probabilistic Sharpe Ratio of each row against `benchmark` (per period)."""
    n = returns.shape[-1]
    sr = sharpe_vec(returns)
    skew = sps.skew(returns, axis=-1)
    kurt = sps.kurtosis(returns, axis=-1, fisher=False)
    scale = np.sqrt(np.maximum(1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr, 1e-12))
    return sps.norm.cdf((sr - benchmark) * math.sqrt(n - 1) / scale)


def expected_max_sharpe_vec(n_trials: float, variance: np.ndarray | float) -> np.ndarray | float:
    """SR0 for `n_trials` unskilled trials; zero when there is a single trial."""
    if n_trials <= 1:
        return 0.0 * np.asarray(variance)
    first = sps.norm.ppf(1.0 - 1.0 / n_trials)
    second = sps.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return np.sqrt(variance) * ((1.0 - EULER_GAMMA) * first + EULER_GAMMA * second)


def dsr_vec(returns: np.ndarray, n_trials: float, variance: np.ndarray | float) -> np.ndarray:
    """Deflated Sharpe Ratio of each row."""
    return psr_vec(returns, expected_max_sharpe_vec(n_trials, variance))


def effective_trials(n_trials: int, mean_correlation: float) -> float:
    """Independent-equivalent trial count for equally correlated trials: rho + (1 - rho) * N."""
    return mean_correlation + (1.0 - mean_correlation) * n_trials


def dsr_power(study: Study, sharpes: Sequence[float], n_trials: float) -> dict[float, float]:
    """Chance a strategy with each true annual Sharpe clears the original DSR >= 0.95 bar (`DSR_REQUIRED`).

    This simulates the acceptance bar as first specified; the live bars are 0.5 for screening and 0.75
    for certification (lab/backtest/holdout.py). Trial variance is at its 1/T floor.
    """
    rng, floor = study.rng, 1.0 / study.bars
    return {
        s: float(
            (
                dsr_vec(simulate(rng, (study.reps, study.bars), s, study.per_year), n_trials, floor)
                >= DSR_REQUIRED
            ).mean()
        )
        for s in sharpes
    }


def required_sharpe(study: Study, n_trials: float, power: float = POWER, top: float = 6.0) -> float:
    """Smallest true annual Sharpe (to 0.1) that clears the gate with probability `power`."""
    grid = np.arange(0.0, top + 0.05, 0.1)
    rng, floor = study.rng, 1.0 / study.bars
    for s in grid:
        wins = dsr_vec(simulate(rng, (study.reps, study.bars), float(s), study.per_year), n_trials, floor)
        if (wins >= DSR_REQUIRED).mean() >= power:
            return float(round(s, 1))
    return math.inf


class Search(NamedTuple):
    """A pool of skill-free strategies from which the best one is picked."""

    strategies: int
    correlation: float


def selection_dsrs(study: Study, search: Search, assumed_trials: dict[str, float]) -> dict[str, np.ndarray]:
    """Deflated Sharpe of the best skill-free strategy, per run, under each assumed trial count.

    Strategies share one common factor so their pairwise correlation is `search.correlation`.
    The trial variance is the pool's own Sharpe variance, floored at 1/T like the real gate.
    """
    rng, floor = study.rng, 1.0 / study.bars
    out = {name: np.empty(study.reps) for name in assumed_trials}
    for rep in range(study.reps):
        common = rng.standard_normal(study.bars)
        own = simulate(rng, (search.strategies, study.bars), 0.0, study.per_year)
        pool = math.sqrt(search.correlation) * common + math.sqrt(1.0 - search.correlation) * own
        best = pool[np.argmax(sharpe_vec(pool))][None, :]
        variance = max(float(np.var(sharpe_vec(pool), ddof=1)), floor)
        for name, n in assumed_trials.items():
            out[name][rep] = dsr_vec(best, n, variance)[0]
    return out


def false_positive_rate(dsrs: np.ndarray, threshold: float) -> float:
    """Share of runs where the best skill-free strategy would be accepted."""
    return float((dsrs >= threshold).mean())


def calibrated_threshold(dsrs: np.ndarray, rate: float = 0.05) -> float:
    """The DSR cut-off that accepts a skill-free best-of-N pick with probability `rate`."""
    return float(np.quantile(dsrs, 1.0 - rate))


def power_at(study: Study, sharpe: float, n_trials: float, threshold: float) -> float:
    """Chance a strategy with true annual `sharpe` clears DSR >= `threshold`."""
    returns = simulate(study.rng, (study.reps, study.bars), sharpe, study.per_year)
    return float((dsr_vec(returns, n_trials, 1.0 / study.bars) >= threshold).mean())


def required_years(
    study: Study, sharpe: float, n_trials: float, threshold: float, max_years: float = 30.0
) -> float:
    """Years of data (half-year steps up to `max_years`) for `sharpe` to clear `threshold` 80% of the time."""
    for half_years in range(1, int(max_years * 2) + 1):
        longer = Study(int(study.per_year * half_years / 2), study.per_year, study.reps, study.seed)
        if power_at(longer, sharpe, n_trials, threshold) >= POWER:
            return half_years / 2
    return math.inf


def fold_sharpes(returns: np.ndarray, folds: int) -> np.ndarray:
    """Per-period Sharpe in each of `folds` contiguous folds (rows are runs)."""
    edges = np.linspace(0, returns.shape[-1], folds + 1).astype(int)
    return np.stack([sharpe_vec(returns[..., a:b]) for a, b in pairwise(edges)], -1)


def alpha_noise(study: Study, rng: np.random.Generator, alpha_sharpe: float, vol: float = 0.2):
    """Idiosyncratic strategy returns with the given annual Sharpe and annual volatility."""
    sigma = vol / math.sqrt(study.per_year)
    return sigma * simulate(rng, (study.reps, study.bars), alpha_sharpe, study.per_year)


class Skill(NamedTuple):
    """A simulated strategy: `beta` times the benchmark plus independent skill."""

    beta: float
    alpha_sharpe: float


def strategy_returns(study: Study, benchmark: np.ndarray, skill: Skill) -> np.ndarray:
    """Simulated strategy returns, one row per run."""
    return skill.beta * benchmark[None, :] + alpha_noise(study, study.rng, skill.alpha_sharpe)


def fold_pass_probability(
    study: Study, benchmark: np.ndarray, skill: Skill, folds: int = 4, needed: int = 3
) -> float:
    """Chance of out-scoring buy-and-hold's Sharpe in `needed` of `folds` folds.

    `benchmark` is the real buy-and-hold return path.
    """
    returns = strategy_returns(study, benchmark, skill)
    wins = fold_sharpes(returns, folds) > fold_sharpes(benchmark[None, :], folds)
    return float((wins.sum(axis=-1) >= needed).mean())


def alpha_t_stats(returns: np.ndarray, benchmark: np.ndarray) -> np.ndarray:
    """t-statistic of the intercept in a regression of each row on the benchmark."""
    x = benchmark - benchmark.mean()
    y = returns - returns.mean(axis=-1, keepdims=True)
    slope = (y @ x) / (x @ x)
    resid = y - slope[:, None] * x[None, :]
    n = returns.shape[-1]
    se = np.sqrt((resid**2).sum(axis=-1) / (n - 2) / n)
    intercept = returns.mean(axis=-1) - slope * benchmark.mean()
    return intercept / se


def positive_fold_probability(
    study: Study, benchmark: np.ndarray, skill: Skill, folds: int = 4, needed: int = 3
):
    """Chance that the strategy's own Sharpe is positive in `needed` of `folds` folds (no benchmark race)."""
    positive = fold_sharpes(strategy_returns(study, benchmark, skill), folds) > 0
    return float((positive.sum(axis=-1) >= needed).mean())


def alpha_pass_probability(
    study: Study, benchmark: np.ndarray, skill: Skill, t_required: float = 3.0
) -> float:
    """Chance that the strategy's alpha against the benchmark has a t-statistic of at least `t_required`.

    Harvey, Liu and Zhu argue new discoveries need t >= 3 given how many things get tried.
    """
    returns = strategy_returns(study, benchmark, skill)
    return float((alpha_t_stats(returns, benchmark) >= t_required).mean())
