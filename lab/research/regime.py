"""Volatility regimes from a causal GARCH(1,1).

The model is refit on an expanding window every `refit_every` bars, and between
refits its parameters are held fixed while the variance recursion runs forward.
The forecast stored at bar t therefore uses only returns up to t and parameters
fitted on returns up to the last refit, so it can be used as a "don't trade"
filter without look-ahead. A hidden Markov model was considered and dropped:
hmmlearn has no Python 3.14 wheels, and volatility already captures what we
need as a risk gate.
"""

from __future__ import annotations

import warnings
from typing import NamedTuple

import numpy as np
import pandas as pd
from arch import arch_model
from scipy import stats as sps

SCALE = 100.0  # arch fits better on returns in percent


class GarchParams(NamedTuple):
    """GARCH(1,1) coefficients: variance = omega + alpha * r^2 + beta * previous variance."""

    omega: float
    alpha: float
    beta: float


def fit_garch(returns_pct: np.ndarray) -> GarchParams:
    """Maximum-likelihood GARCH(1,1) with a zero mean."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = arch_model(returns_pct, mean="Zero", vol="GARCH", p=1, q=1, rescale=False).fit(
            disp="off", show_warning=False
        )
    params = result.params
    return GarchParams(float(params["omega"]), float(params["alpha[1]"]), float(params["beta[1]"]))


def variance_forecasts(returns_pct: np.ndarray, params: GarchParams, initial: float) -> np.ndarray:
    """Entry t is the variance forecast for bar t + 1, given returns up to bar t."""
    out = np.empty(len(returns_pct))
    variance = initial
    for t, r in enumerate(returns_pct):
        variance = params.omega + params.alpha * r * r + params.beta * variance
        out[t] = variance
    return out


def garch_variance(returns: pd.Series, min_obs: int = 500, refit_every: int = 60) -> pd.Series:
    """Causal one-step variance forecast per bar (NaN before `min_obs` bars)."""
    r = returns.to_numpy(float) * SCALE
    out = np.full(len(r), np.nan)
    initial = float(np.var(r[:min_obs]))
    for start in range(min_obs - 1, len(r), refit_every):
        end = min(start + refit_every, len(r))
        params = fit_garch(r[: start + 1])
        out[start:end] = variance_forecasts(r[:end], params, initial)[start:end]
    return pd.Series(out / SCALE**2, index=returns.index)


def high_vol_flags(variance: pd.Series, quantile: float = 0.8, min_periods: int = 250) -> pd.Series:
    """True where the forecast sits above its own expanding `quantile`, as known at that bar."""
    threshold = variance.expanding(min_periods=min_periods).quantile(quantile)
    return (variance >= threshold) & threshold.notna()


class RegimeReport(NamedTuple):
    """How well the variance forecast ranks the next bar's absolute return."""

    observations: int
    rank_corr: float
    abs_return_high_bps: float
    abs_return_low_bps: float
    share_high: float


def regime_report(returns: pd.Series, variance: pd.Series, flags: pd.Series) -> RegimeReport:
    """Compare next-bar absolute returns inside and outside the high-volatility regime."""
    nxt = returns.abs().shift(-1)
    frame = pd.DataFrame({"v": variance, "next": nxt, "flag": flags}).dropna()
    frame = frame[variance.reindex(frame.index).notna()]
    corr = float(sps.spearmanr(frame["v"], frame["next"])[0])
    high = frame[frame["flag"].astype(bool)]["next"]
    low = frame[~frame["flag"].astype(bool)]["next"]
    return RegimeReport(
        len(frame),
        corr,
        float(high.mean() * 1e4) if len(high) else 0.0,
        float(low.mean() * 1e4) if len(low) else 0.0,
        float(frame["flag"].astype(bool).mean()),
    )
