"""Walk-forward ARIMA/SARIMAX skill on returns.

Refits happen every `refit_every` bars on data up to that point; between refits
the parameters are held fixed and the filter runs forward, so the prediction for
bar t uses only bars before t. Any exogenous series must already be lagged by
the caller so that its value at t was known before t began.
"""

from __future__ import annotations

import warnings
from typing import NamedTuple

import numpy as np
import pandas as pd
from statsmodels.tsa.statespace.sarimax import SARIMAX


class Skill(NamedTuple):
    """Out-of-sample accuracy against a forecast of zero (a fair coin on returns)."""

    observations: int
    mse_model: float
    mse_zero: float
    skill: float
    hit_rate: float


def walk_forward_predictions(
    y: np.ndarray, x: np.ndarray | None, order: tuple[int, int, int], min_obs: int, refit_every: int
) -> np.ndarray:
    """One-step predictions for every bar from `min_obs` on (NaN before)."""
    pred = np.full(len(y), np.nan)
    for start in range(min_obs, len(y), refit_every):
        end = min(start + refit_every, len(y))
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            fitted = SARIMAX(y[:start], exog=None if x is None else x[:start], order=order).fit(disp=False)
            applied = fitted.apply(y[:end], exog=None if x is None else x[:end], refit=False)
        pred[start:end] = applied.fittedvalues[start:end]
    return pred


def arima_skill(
    returns: pd.Series,
    exog: pd.DataFrame | None = None,
    order: tuple[int, int, int] = (1, 0, 1),
    min_obs: int = 500,
    refit_every: int = 90,
) -> Skill:
    """One-step walk-forward forecasts; skill = 1 - MSE(model) / MSE(zero), positive means it helps."""
    y = returns.to_numpy(float)
    x = None if exog is None else exog.to_numpy(float)
    pred = walk_forward_predictions(y, x, order, min_obs, refit_every)
    mask = ~np.isnan(pred)
    actual, forecast = y[mask], pred[mask]
    mse_model = float(np.mean((actual - forecast) ** 2))
    mse_zero = float(np.mean(actual**2))
    hits = float(np.mean(np.sign(forecast) == np.sign(actual)))
    return Skill(int(mask.sum()), mse_model, mse_zero, 1.0 - mse_model / mse_zero, hits)
