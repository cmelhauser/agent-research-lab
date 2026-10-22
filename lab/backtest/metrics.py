"""Performance statistics and the overfitting-aware Sharpe ratios.

All Sharpe ratios are per period (not annualised). Kurtosis is the raw
kurtosis (3 for a normal distribution). Formulas follow Bailey and Lopez de
Prado, "The Sharpe Ratio Efficient Frontier" (PSR, MinTRL) and "The Deflated
Sharpe Ratio" (DSR); see docs/research/quant-validation.md.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from scipy import stats as sps

EULER_GAMMA = 0.5772156649015329


def spread(values: np.ndarray, ddof: int = 0) -> float:
    """Standard deviation, or 0 when the values are constant up to floating-point noise.

    A constant non-zero series (a cash yield) has a computed deviation of about 1e-19, which would turn
    into an astronomical Sharpe ratio.
    """
    std = float(np.std(values, ddof=ddof))
    return std if std > 1e-12 * max(abs(float(np.mean(values))), 1e-12) else 0.0


def sharpe(returns: pd.Series) -> float:
    """Mean over sample standard deviation; 0 when there is no variation."""
    r = returns.dropna().to_numpy(float)
    if len(r) < 2:
        return 0.0
    std = spread(r, ddof=1)
    return float(np.mean(r)) / std if std > 0 else 0.0


def annualized_sharpe(returns: pd.Series, periods_per_year: float) -> float:
    """Sharpe scaled to a year by the square root of time."""
    return sharpe(returns) * math.sqrt(periods_per_year)


def moments(returns: pd.Series) -> tuple[int, float, float, float]:
    """Sample size, Sharpe, skewness and raw kurtosis."""
    r = returns.dropna().to_numpy(float)
    skew = float(sps.skew(r)) if len(r) > 2 and spread(r) > 0 else 0.0
    kurt = float(sps.kurtosis(r, fisher=False)) if len(r) > 3 and spread(r) > 0 else 3.0
    return len(r), sharpe(returns), skew, kurt


def _sr_std(sr: float, skew: float, kurt: float) -> float:
    """Standard-error factor: sqrt(1 - skew * SR + (kurt - 1) / 4 * SR^2)."""
    return math.sqrt(max(1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr, 1e-12))


def probabilistic_sharpe(returns: pd.Series, benchmark: float = 0.0) -> float:
    """PSR: probability that the true Sharpe exceeds `benchmark` (per period)."""
    n, sr, skew, kurt = moments(returns)
    if n < 3:
        return 0.5
    z = (sr - benchmark) * math.sqrt(n - 1) / _sr_std(sr, skew, kurt)
    return float(sps.norm.cdf(z))


def expected_max_sharpe(n_trials: int, trial_variance: float) -> float:
    """SR0: the best Sharpe that `n_trials` unskilled trials would be expected to show."""
    if n_trials <= 1 or trial_variance <= 0:
        return 0.0
    first = sps.norm.ppf(1.0 - 1.0 / n_trials)
    second = sps.norm.ppf(1.0 - 1.0 / (n_trials * math.e))
    return math.sqrt(trial_variance) * ((1.0 - EULER_GAMMA) * first + EULER_GAMMA * second)


def deflated_sharpe(returns: pd.Series, n_trials: int, trial_variance: float) -> float:
    """DSR: PSR measured against the best Sharpe that `n_trials` chance trials would produce."""
    return probabilistic_sharpe(returns, expected_max_sharpe(n_trials, trial_variance))


def min_track_record(returns: pd.Series, benchmark: float = 0.0, confidence: float = 0.95) -> float:
    """Observations needed to be `confidence` sure the Sharpe beats `benchmark`; inf if it doesn't."""
    _, sr, skew, kurt = moments(returns)
    if sr <= benchmark:
        return math.inf
    z = float(sps.norm.ppf(confidence))
    return 1.0 + _sr_std(sr, skew, kurt) ** 2 * (z / (sr - benchmark)) ** 2


def max_drawdown(returns: pd.Series) -> float:
    """Largest peak-to-trough fall of compounded equity as a positive fraction; the start is a peak."""
    equity = (1.0 + returns.fillna(0.0)).cumprod()
    peak = np.maximum(equity.cummax(), 1.0)  # a loss on the first bar is a drawdown from the starting capital
    return float((1.0 - equity / peak).max()) if len(equity) else 0.0
