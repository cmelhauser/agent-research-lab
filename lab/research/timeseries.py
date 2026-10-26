"""Time-series study: Kalman trend, Markov-switching variance, Hurst filter and BTC/ETH lead-lag.

Pre-registered in docs/research/preregistration-timeseries.md before any variant was run. Four one-change
variants of the shadow candidate `btc+eth-ensemble`, judged with the same replacement and risk-reducer rules
as the moments study. Pre-2025 data only. Every model is fitted on past data only and applied with a forward
recursion.
"""

from __future__ import annotations

import argparse
import warnings
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pandas as pd
from statsmodels.stats.diagnostic import acorr_ljungbox, het_arch
from statsmodels.tsa.regime_switching.markov_regression import MarkovRegression
from statsmodels.tsa.statespace.structural import UnobservedComponents
from statsmodels.tsa.stattools import grangercausalitytests

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.research.classical import PER_YEAR, cagr
from lab.research.moments import (
    ASSETS,
    DATASETS,
    OVERLAY_SCALE,
    annual_vol,
    base_sigma,
    decision_text,
    diagnostic_text,
    ensemble_rule,
    expanding_ols,
    exposure,
    judge_all,
    log_returns,
    variant_returns,
)
from lab.research.portfolio import CANDIDATE, yearly_rows
from lab.research.report import markdown_table
from lab.research.split import training

VARIANTS = ("kalman-trend", "markov-vol", "hurst-filter", "leadlag")
N_TRIALS = 26  # the twenty-two already counted plus four variants
STATE_MIN, STATE_EVERY = 500, 90
HURST_WINDOW = 250
HURST_LAGS = (1, 2, 4, 8, 16)
LEAD_MIN, LEAD_EVERY = 250, 30


def refit_starts(n: int) -> range:
    """The bars at which the state-space and regime models are refitted."""
    return range(STATE_MIN, n, STATE_EVERY)


def kalman_slope(close: pd.Series) -> pd.Series:
    """Filtered slope of a local linear trend on the log close; parameters refit on past data only."""
    y = np.log(close.to_numpy(float))
    out = np.full(len(y), np.nan)
    params = None
    for start in refit_starts(len(y)):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                params = UnobservedComponents(y[:start], level="local linear trend").fit(disp=False).params
        except (
            ValueError,
            np.linalg.LinAlgError,
        ):
            pass
        if params is None:
            continue
        filtered = UnobservedComponents(y, level="local linear trend").filter(params)
        out[start : start + STATE_EVERY] = filtered.filtered_state[1][start : start + STATE_EVERY]
    return pd.Series(out, index=close.index)


def markov_high_probability(close: pd.Series) -> pd.Series:
    """Filtered probability of the high-variance regime of a two-regime switching-variance model."""
    r = log_returns(close).fillna(0.0).to_numpy() * 100.0
    out = np.full(len(r), np.nan)
    params, high = None, 0
    for start in refit_starts(len(r)):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                model = MarkovRegression(r[:start], k_regimes=2, trend="c", switching_variance=True)
                fit = model.fit(disp=False)
            params = np.asarray(fit.params)
            names = list(model.param_names)
            high = int(np.argmax([fit.params[names.index(f"sigma2[{k}]")] for k in range(2)]))
        except (ValueError, np.linalg.LinAlgError):
            warnings.warn(
                "Markov refit failed; keeping the previous parameters", RuntimeWarning, stacklevel=2
            )
        if params is None:
            continue
        filtered = MarkovRegression(r, k_regimes=2, trend="c", switching_variance=True).filter(params)
        out[start : start + STATE_EVERY] = np.asarray(filtered.filtered_marginal_probabilities)[
            start : start + STATE_EVERY, high
        ]
    return pd.Series(out, index=close.index)


def hurst(close: pd.Series, window: int = HURST_WINDOW) -> pd.Series:
    """Variance-ratio Hurst exponent over a trailing window: half the slope of log variance on log lag."""
    logp = np.log(close)
    log_var = np.column_stack([np.log(logp.diff(k).rolling(window).var().to_numpy()) for k in HURST_LAGS])
    x = np.log(np.array(HURST_LAGS, float))
    x = x - x.mean()
    slope = ((log_var - log_var.mean(axis=1, keepdims=True)) * x).sum(axis=1) / (x**2).sum()
    return pd.Series(slope / 2.0, index=close.index)


def lead_lag_forecasts(closes: pd.DataFrame) -> dict[str, pd.Series]:
    """Out-of-sample VAR(1) forecast of each asset's next-day log return from both assets' latest returns."""
    returns = np.log(closes).diff()
    design = np.column_stack([np.ones(len(returns)), *[returns[c] for c in closes.columns]])
    return {
        asset: pd.Series(
            expanding_ols(design, returns[asset].shift(-1).to_numpy(), LEAD_MIN, LEAD_EVERY),
            index=closes.index,
        )
        for asset in closes.columns
    }


class TsInputs(NamedTuple):
    """Bars per asset and the lead-lag forecasts, indexed by event time."""

    bars: dict[str, pd.DataFrame]
    forecasts: dict[str, pd.Series]


def prepare(frames: dict[str, pd.DataFrame]) -> TsInputs:
    """Sort the bars and fit the cross-asset lead-lag forecasts."""
    bars = {p: frames[p].sort_values(EVENT_TIME).reset_index(drop=True) for p in ASSETS}
    closes = pd.DataFrame({p: bars[p].set_index(EVENT_TIME)["close"] for p in ASSETS}).dropna()
    return TsInputs(bars, lead_lag_forecasts(closes))


def candidate_where_missing(signal: pd.Series, own: pd.Series, candidate: pd.Series) -> pd.Series:
    """`own` where the model has a value, the candidate's position until then."""
    return own.where(signal.notna(), candidate)


def kalman_rule(bars: pd.DataFrame, _inputs: TsInputs) -> pd.Series:
    """Long when the filtered slope is positive, volatility targeted; the candidate until the model exists."""
    close = bars["close"]
    slope = kalman_slope(close)
    own = (slope > 0).astype(float) * exposure(base_sigma(close))
    return candidate_where_missing(slope, own, ensemble_rule(close))


def markov_rule(bars: pd.DataFrame, _inputs: TsInputs) -> pd.Series:
    """The candidate, halved on days when the high-variance regime is more likely than not."""
    close = bars["close"]
    flag = (markov_high_probability(close) > 0.5).astype(float)
    return ensemble_rule(close) * (1.0 - OVERLAY_SCALE * flag)


def hurst_rule(bars: pd.DataFrame, _inputs: TsInputs) -> pd.Series:
    """The candidate, halved on days when the trailing Hurst exponent is not above one half."""
    close = bars["close"]
    h = hurst(close)
    weak = (h.notna() & (h <= 0.5)).astype(float)
    return ensemble_rule(close) * (1.0 - OVERLAY_SCALE * weak)


def lead_lag_rule_for(asset: str) -> Callable[[pd.DataFrame, TsInputs], pd.Series]:
    """Long when the VAR forecast for `asset` is positive, volatility targeted."""

    def rule(bars: pd.DataFrame, inputs: TsInputs) -> pd.Series:
        """The variant's long-or-flat position from its forecast and the volatility target."""
        close = bars["close"]
        forecast = pd.Series(
            inputs.forecasts[asset].reindex(pd.DatetimeIndex(bars[EVENT_TIME])).to_numpy(), index=close.index
        )
        own = (forecast > 0).astype(float) * exposure(base_sigma(close))
        return candidate_where_missing(forecast, own, ensemble_rule(close))

    return rule


def rules_for(asset: str) -> dict:
    """The rule table for one asset (the lead-lag rule depends on which asset it trades)."""
    return {
        CANDIDATE: lambda b, _: ensemble_rule(b["close"]),
        "kalman-trend": kalman_rule,
        "markov-vol": markov_rule,
        "hurst-filter": hurst_rule,
        "leadlag": lead_lag_rule_for(asset),
    }


def dispatch(bars: pd.DataFrame, inputs: TsInputs, variant: str) -> pd.Series:
    """Positions of one variant on the asset whose bars are given."""
    asset = next((a for a in ASSETS if inputs.bars[a] is bars), None)  # `variant_leg` passes the stored frame
    if asset is None:
        raise LabError("dispatch needs one of the prepared frames, not a copy")
    return rules_for(asset)[variant](bars, inputs)


RULES: dict[str, Callable[[pd.DataFrame, TsInputs], pd.Series]] = {
    name: (lambda b, i, n=name: dispatch(b, i, n)) for name in (CANDIDATE, *VARIANTS)
}


def dependence_rows(closes: pd.DataFrame) -> list[list[object]]:
    """Ljung-Box, ARCH-LM and Hurst results for each asset."""
    rows: list[list[object]] = []
    returns = np.log(closes).diff().dropna()
    for asset in closes.columns:
        r = returns[asset]
        ljung = float(acorr_ljungbox(r, lags=[10])["lb_pvalue"].iloc[0])
        ljung_sq = float(acorr_ljungbox(r**2, lags=[10])["lb_pvalue"].iloc[0])
        rows += [
            [asset, "Ljung-Box p-value, returns (10 lags)", ljung],
            [asset, "Ljung-Box p-value, squared returns (10 lags)", ljung_sq],
            [asset, "ARCH-LM p-value (10 lags)", float(het_arch(r, nlags=10)[1])],
            [asset, "Hurst exponent, whole history", float(hurst(closes[asset], len(closes) - 16).iloc[-1])],
        ]
    return rows


def granger_rows(closes: pd.DataFrame) -> list[list[object]]:
    """Granger-causality p-values of each coin's returns on the other's next-day return (1 lag)."""
    returns = np.log(closes).diff().dropna()
    rows: list[list[object]] = []
    for cause, effect in (("BTC-USD", "ETH-USD"), ("ETH-USD", "BTC-USD")):
        test = grangercausalitytests(returns[[effect, cause]], maxlag=1)
        rows.append([f"{cause} -> {effect}", "Granger p-value (1 lag)", float(test[1][0]["ssr_ftest"][1])])
    return rows


def context_rows(closes: pd.DataFrame) -> list[list[object]]:
    """Serial dependence in returns and squared returns, ARCH effects, Hurst and Granger tests."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return dependence_rows(closes) + granger_rows(closes)


def timeseries_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered comparison and the context tests on pre-2025 daily bars."""
    frames = {}
    for product in ASSETS:
        frames[product] = training(store.read(DATASETS[product]))
        frames[product][EVENT_TIME] = pd.to_datetime(frames[product][EVENT_TIME])
    inputs = prepare(frames)
    start = max(f[EVENT_TIME].min() for f in frames.values())
    returns = variant_returns(inputs, start, rules=RULES, names=VARIANTS)
    judged = judge_all(returns, VARIANTS, N_TRIALS)
    rows = [
        [
            name,
            annualized_sharpe(returns[name], PER_YEAR),
            annual_vol(returns[name]),
            max_drawdown(returns[name]),
            cagr(returns[name]),
        ]
        for name in returns
    ]
    verdict_rows = [
        [
            j.verdict.name,
            j.verdict.p_better,
            j.verdict.drawdown_ok,
            j.verdict.dsr,
            j.vol_ratio,
            j.verdict.qualifies,
            j.risk_reducer,
        ]
        for j in judged
    ]
    closes = pd.DataFrame({p: inputs.bars[p].set_index(EVENT_TIME)["close"] for p in ASSETS}).dropna()
    return "\n\n".join(
        [
            "# Time-series study: Kalman trend, Markov-switching variance, Hurst filter, lead-lag",
            "Generated by `lab research timeseries`. Pre-registered in "
            "`docs/research/preregistration-timeseries.md` before any variant was run. "
            f"{len(returns)} daily bars, {returns.index.min():%Y-%m-%d} to {returns.index.max():%Y-%m-%d}, "
            "the same dates for every row. 10 bps per side. The 2025+ holdout is not read.",
            decision_text(judged),
            "## Headline numbers",
            markdown_table(["strategy", "Sharpe", "annual vol", "max DD", "CAGR"], rows),
            f"## Against the candidate ({N_TRIALS} trials for the Deflated Sharpe)",
            markdown_table(
                [
                    "variant",
                    "P(Sharpe > candidate)",
                    "drawdown no larger",
                    "DSR",
                    "vol ratio",
                    "replaces",
                    "risk reducer",
                ],
                verdict_rows,
            ),
            "Replacement: probability at least 0.8, drawdown no larger, Deflated Sharpe at least 0.75. "
            "Risk reducer: volatility at most 0.9 of the candidate's, drawdown no larger, probability at "
            "least 0.4, Deflated Sharpe at least 0.75.",
            "## Diagnostic: is a risk reducer more than simply holding less?",
            diagnostic_text(inputs, judged, returns, RULES),
            "## Context: serial dependence, long memory and lead-lag",
            markdown_table(["series", "test", "value"], context_rows(closes)),
            "## Sharpe by calendar year",
            markdown_table(["year", *returns.columns], yearly_rows(returns)),
        ]
    )
