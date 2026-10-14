"""Small, well-tested statistics used by the research reports."""

from __future__ import annotations

import warnings
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy import stats as sps
from statsmodels.tsa.stattools import adfuller, kpss

ALPHA = 0.05


class Stationarity(NamedTuple):
    """ADF (null: unit root) and KPSS (null: stationary) results."""

    adf_p: float
    kpss_p: float
    verdict: str


def stationarity(series: pd.Series) -> Stationarity:
    """Classify a series using both tests, since each alone is easy to fool."""
    values = series.dropna().to_numpy(float)
    adf_p = float(adfuller(values, autolag="AIC", result_object=True).pvalue)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # KPSS warns when the p-value is off its lookup table
        kpss_p = float(kpss(values, regression="c", nlags="auto")[1])
    if adf_p < ALPHA <= kpss_p:
        verdict = "stationary"
    elif kpss_p < ALPHA <= adf_p:
        verdict = "unit root"
    else:
        verdict = "inconclusive"
    return Stationarity(adf_p, kpss_p, verdict)


class InformationCoefficient(NamedTuple):
    """Rank correlation between a signal and the return that followed it."""

    ic: float
    n: int
    t_stat: float
    p_value: float


def information_coefficient(signal: pd.Series, forward: pd.Series, horizon: int) -> InformationCoefficient:
    """Spearman IC of `signal` against `forward` returns.

    Returns that look `horizon` bars ahead overlap, so neighbouring rows are not
    independent. The significance test therefore uses n / horizon observations.
    """
    pair = pd.concat([signal, forward], axis=1).dropna()
    n = len(pair)
    if n < 3 or pair.iloc[:, 0].nunique() < 2 or pair.iloc[:, 1].nunique() < 2:
        return InformationCoefficient(0.0, n, 0.0, 1.0)
    ic = float(sps.spearmanr(pair.iloc[:, 0], pair.iloc[:, 1])[0])
    n_eff = max(n // horizon, 3)
    t_stat = ic * float(np.sqrt((n_eff - 2) / max(1 - ic * ic, 1e-12)))
    p_value = float(2 * sps.t.sf(abs(t_stat), n_eff - 2))
    return InformationCoefficient(ic, n, t_stat, p_value)


class Edge(NamedTuple):
    """What trading a directional signal would have earned, before costs."""

    events: int
    mean_bps: float
    hit_rate: float


def directional_edge(signal: pd.Series, forward: pd.Series) -> Edge:
    """Mean forward return (basis points) in the signalled direction, over bars where it fires."""
    pair = pd.concat([signal, forward], axis=1).dropna()
    fired = pair[pair.iloc[:, 0] != 0]
    if fired.empty:
        return Edge(0, 0.0, 0.0)
    directional = np.sign(fired.iloc[:, 0]) * fired.iloc[:, 1]
    return Edge(len(fired), float(directional.mean() * 1e4), float((directional > 0).mean()))


def benjamini_hochberg(p_values: list[float]) -> list[float]:
    """False-discovery-rate adjusted p-values (q-values), in the input order."""
    p = np.asarray(p_values, float)
    n = len(p)
    order = np.argsort(p)
    scaled = p[order] * n / np.arange(1, n + 1)
    adjusted = np.minimum.accumulate(scaled[::-1])[::-1]
    out = np.empty(n)
    out[order] = np.minimum(adjusted, 1.0)
    return out.tolist()
