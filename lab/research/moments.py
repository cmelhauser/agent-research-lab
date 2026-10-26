"""Moments study: variance models, tail-shape signals, a PCA factor and an AR forecast.

Pre-registered in docs/research/preregistration-moments.md before any variant was run. Six variants of the
shadow candidate `btc+eth-ensemble` each change one thing; the decision rules (replacement and risk reducer)
are fixed there. Pre-2025 data only.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy import stats as sps

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR, TARGET_VOL, cagr, sma_trend
from lab.research.improve import Leg
from lab.research.portfolio import (
    CANDIDATE,
    ENSEMBLE_WINDOWS,
    ETH_DAILY,
    Verdict,
    ensemble_rule,
    judge,
    yearly_rows,
)
from lab.research.regime import garch_variance
from lab.research.report import markdown_table
from lab.research.split import training

ASSETS = ("BTC-USD", "ETH-USD")
DATASETS = {
    "BTC-USD": DAILY,
    "ETH-USD": ETH_DAILY,
    "LTC-USD": "coinbase/candles/LTC-USD/86400",
}
EWMA_LAMBDA = 0.94
MOMENT_WINDOW = 60
FLAG_MIN = 250
OVERLAY_SCALE = 0.5
HAR_MIN, HAR_EVERY = 250, 30
AR_LAGS, AR_MIN, AR_EVERY = 5, 250, 30
N_TRIALS = 22  # the sixteen already counted plus six variants
VARIANTS = ("ewma-vol", "har-vol", "garch-vol", "moment-overlay", "absorption-overlay", "ar-trend")
VOL_RATIO_MAX = 0.90
MIN_P_NOT_WORSE = 0.40
COSTS = Costs(5.0, 5.0)


def log_returns(close: pd.Series) -> pd.Series:
    """Daily log returns."""
    return np.log(close).diff()


def base_sigma(close: pd.Series) -> pd.Series:
    """The base strategy's annualised volatility estimate: 30-day trailing standard deviation."""
    return log_returns(close).rolling(30).std() * math.sqrt(PER_YEAR)


def ewma_sigma(close: pd.Series) -> pd.Series:
    """RiskMetrics EWMA volatility, annualised."""
    variance = (log_returns(close) ** 2).ewm(alpha=1 - EWMA_LAMBDA, adjust=False, min_periods=30).mean()
    return np.sqrt(variance * PER_YEAR)


MAX_LOG_RANGE = 0.4  # a day's high/low ratio above e^0.4 (about 49%) is a bad tick, not volatility


def parkinson(bars: pd.DataFrame) -> pd.Series:
    """Parkinson's range-based daily variance estimate, with the log range clipped at `MAX_LOG_RANGE`.

    Coinbase has bad-tick daily bars (BTC 2017-04-15, ETH 2017-06-21, a low near zero) that inflated the
    estimate eight-fold and made the HAR overlay look like a risk reducer when it was only holding less.
    """
    return np.log(bars["high"] / bars["low"]).clip(upper=MAX_LOG_RANGE) ** 2 / (4 * math.log(2))


def expanding_ols(x: np.ndarray, y: np.ndarray, min_obs: int, every: int) -> np.ndarray:
    """Out-of-sample OLS predictions: row t uses only pairs whose target was known by the last refit."""
    out = np.full(len(x), np.nan)
    valid = np.isfinite(x).all(axis=1) & np.isfinite(y)
    for start in range(min_obs, len(x), every):
        rows = np.flatnonzero(valid[:start])
        if len(rows) < x.shape[1] + 1:
            continue
        beta = np.linalg.lstsq(x[rows], y[rows], rcond=None)[0]
        end = min(start + every, len(x))
        out[start:end] = x[start:end] @ beta
    return out


def har_sigma(bars: pd.DataFrame, fallback: pd.Series) -> pd.Series:
    """Annualised volatility from a HAR forecast of next-day Parkinson variance (`fallback` until then)."""
    rv = parkinson(bars)
    design = np.column_stack([np.ones(len(rv)), rv, rv.rolling(5).mean(), rv.rolling(22).mean()])
    predicted = expanding_ols(design, rv.shift(-1).to_numpy(), HAR_MIN, HAR_EVERY)
    floor = 0.25 * rv.rolling(30).mean().to_numpy()
    forecast = np.where(np.isfinite(predicted), np.maximum(predicted, floor), np.nan)
    sigma = pd.Series(np.sqrt(forecast * PER_YEAR), index=rv.index)
    return sigma.fillna(fallback)


def garch_sigma(close: pd.Series, fallback: pd.Series) -> pd.Series:
    """Annualised volatility from the causal GARCH(1,1) one-step forecast; `fallback` before it exists."""
    variance = garch_variance(log_returns(close).fillna(0.0))
    return pd.Series(np.sqrt(variance.to_numpy() * PER_YEAR), index=close.index).fillna(fallback)


def exposure(sigma: pd.Series) -> pd.Series:
    """Volatility targeting: exposure capped at one, flat while no estimate exists."""
    return (TARGET_VOL / sigma).clip(upper=1.0).fillna(0.0)


def trend(close: pd.Series) -> pd.Series:
    """Mean of the SMA 50/100/150/200 indicators."""
    return pd.concat([sma_trend(close, w) for w in ENSEMBLE_WINDOWS], axis=1).mean(axis=1)


def expanding_flag(values: pd.Series, quantile: float, above: bool) -> pd.Series:
    """True where the value is beyond its own expanding quantile, as known at that bar."""
    threshold = values.expanding(min_periods=FLAG_MIN).quantile(quantile)
    beyond = values >= threshold if above else values <= threshold
    return (beyond & threshold.notna()).astype(float)


def moment_flag(close: pd.Series) -> pd.Series:
    """1 on days of fat tails (high excess kurtosis) or downside skew (low skewness)."""
    window = log_returns(close).rolling(MOMENT_WINDOW)
    fat, skewed = expanding_flag(window.kurt(), 0.8, True), expanding_flag(window.skew(), 0.2, False)
    return ((fat + skewed) > 0).astype(float)


def absorption_ratio(closes: pd.DataFrame) -> pd.Series:
    """Largest eigenvalue of the 60-day correlation matrix divided by the number of assets."""
    returns = np.log(closes).diff()
    out = np.full(len(returns), np.nan)
    for i in range(MOMENT_WINDOW, len(returns)):
        window = returns.iloc[i - MOMENT_WINDOW + 1 : i + 1]
        with np.errstate(invalid="ignore", divide="ignore"):
            corr = np.corrcoef(window.to_numpy().T)
        out[i] = np.linalg.eigvalsh(corr)[-1] / corr.shape[0] if np.isfinite(corr).all() else np.nan
    return pd.Series(out, index=closes.index)


def ar_forecast(close: pd.Series) -> pd.Series:
    """Out-of-sample AR(5) forecast of the next day's log return, made at each close."""
    r = log_returns(close)
    lags = [r.shift(k) for k in range(AR_LAGS)]
    design = np.column_stack([np.ones(len(r)), *lags])
    return pd.Series(expanding_ols(design, r.shift(-1).to_numpy(), AR_MIN, AR_EVERY), index=close.index)


class Inputs(NamedTuple):
    """Everything a variant may use, indexed by event time."""

    bars: dict[str, pd.DataFrame]
    ratio_flag: pd.Series


def prepare(frames: dict[str, pd.DataFrame]) -> Inputs:
    """Sort the bars and compute the cross-asset absorption-ratio flag."""
    bars = {p: f.sort_values(EVENT_TIME).reset_index(drop=True) for p, f in frames.items()}
    closes = pd.DataFrame({p: b.set_index(EVENT_TIME)["close"] for p, b in bars.items()}).dropna()
    ratio = absorption_ratio(closes)
    return Inputs({p: bars[p] for p in ASSETS}, expanding_flag(ratio, 0.8, True))


def absorption_overlay(bars: pd.DataFrame, inputs: Inputs) -> pd.Series:
    """The candidate's position, halved on days when the absorption ratio is unusually high."""
    flag = inputs.ratio_flag.reindex(pd.DatetimeIndex(bars[EVENT_TIME])).fillna(0.0).to_numpy()
    return ensemble_rule(bars["close"]) * pd.Series(1.0 - OVERLAY_SCALE * flag, index=bars.index)


RULES: dict[str, Callable[[pd.DataFrame, Inputs], pd.Series]] = {
    CANDIDATE: lambda b, _: ensemble_rule(b["close"]),
    "ewma-vol": lambda b, _: trend(b["close"]) * exposure(ewma_sigma(b["close"])),
    "har-vol": lambda b, _: trend(b["close"]) * exposure(har_sigma(b, base_sigma(b["close"]))),
    "garch-vol": lambda b, _: trend(b["close"]) * exposure(garch_sigma(b["close"], base_sigma(b["close"]))),
    "moment-overlay": lambda b, _: (
        ensemble_rule(b["close"]) * (1.0 - OVERLAY_SCALE * moment_flag(b["close"]))
    ),
    "absorption-overlay": absorption_overlay,
    "ar-trend": lambda b, _: (ar_forecast(b["close"]) > 0).astype(float) * exposure(base_sigma(b["close"])),
}


def positions(variant: str, bars: pd.DataFrame, inputs: Inputs) -> pd.Series:
    """Target positions of one variant on one asset's bars."""
    return RULES[variant](bars, inputs)


def variant_leg(
    variant: str, inputs: Inputs, costs: Costs, scale: float = 1.0, rules: dict | None = None
) -> Leg:
    """A variant's two legs combined with equal capital (positions optionally scaled down)."""
    legs = []
    for asset in ASSETS:
        bars = inputs.bars[asset]
        position = (rules or RULES)[variant](bars, inputs) * scale
        result = backtest(bars, position, costs)
        held = position.shift(1).fillna(0.0)
        held.index = result.returns.index
        legs.append(Leg(result.returns, held))
    index = legs[0].returns.index.intersection(legs[1].returns.index)
    return Leg(
        (legs[0].returns.reindex(index) + legs[1].returns.reindex(index)) / 2,
        (legs[0].held.reindex(index) + legs[1].held.reindex(index)) / 2,
    )


def variant_returns(
    inputs: Inputs,
    start: pd.Timestamp,
    costs: Costs = COSTS,
    rules: dict | None = None,
    names: tuple[str, ...] = VARIANTS,
) -> pd.DataFrame:
    """Daily returns of the candidate and every variant on common dates from `start`."""
    legs = {name: variant_leg(name, inputs, costs, rules=rules) for name in (CANDIDATE, *names)}
    common = legs[CANDIDATE].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= start]
    return pd.DataFrame({name: leg.returns.reindex(common) for name, leg in legs.items()})


class Judged(NamedTuple):
    """A variant against the candidate under both pre-registered rules."""

    verdict: Verdict
    vol_ratio: float
    risk_reducer: bool


def annual_vol(returns: pd.Series) -> float:
    """Annualised standard deviation of daily returns."""
    return float(returns.std(ddof=1) * math.sqrt(PER_YEAR))


def judge_all(
    returns: pd.DataFrame,
    names: tuple[str, ...] = VARIANTS,
    n_trials: int = N_TRIALS,
    base: str = CANDIDATE,
) -> list[Judged]:
    """Replacement and risk-reducer verdicts for every variant against the `base` column."""
    base_vol = annual_vol(returns[base])
    out = []
    for verdict in judge(returns, base, names, n_trials):
        ratio = annual_vol(returns[verdict.name]) / base_vol
        reducer = (
            ratio <= VOL_RATIO_MAX
            and verdict.drawdown_ok
            and verdict.p_better >= MIN_P_NOT_WORSE
            and verdict.dsr >= 0.75
        )
        out.append(Judged(verdict, ratio, reducer))
    return out


def qlike(realised: np.ndarray, forecast: np.ndarray) -> float:
    """Mean QLIKE loss of variance forecasts (lower is better)."""
    ratio = realised / forecast
    return float(np.mean(ratio - np.log(ratio) - 1.0))


def variance_rows(asset: str, bars: pd.DataFrame, start: pd.Timestamp) -> list[list[object]]:
    """QLIKE (as a ratio to the base estimate) and rank correlation of each volatility forecaster."""
    close = bars["close"]
    base = base_sigma(close)
    sigmas = {
        "30-day trailing (base)": base,
        "EWMA 0.94": ewma_sigma(close),
        "HAR (Parkinson)": har_sigma(bars, base),
        "GARCH(1,1)": garch_sigma(close, base),
    }
    target = parkinson(bars).shift(-1)
    usable = (pd.DatetimeIndex(bars[EVENT_TIME]) >= start) & target.gt(0).to_numpy()
    for sigma in sigmas.values():
        usable &= sigma.gt(0).to_numpy()
    realised = target[usable].to_numpy()
    forecasts = {name: (sigma[usable] ** 2 / PER_YEAR).to_numpy() for name, sigma in sigmas.items()}
    baseline = qlike(realised, forecasts["30-day trailing (base)"])
    return [
        [asset, name, qlike(realised, f) / baseline, float(sps.spearmanr(f, realised)[0])]
        for name, f in forecasts.items()
    ]


def ar_skill_rows(asset: str, bars: pd.DataFrame, start: pd.Timestamp) -> list[list[object]]:
    """AR(5) out-of-sample R-squared against a zero forecast, and its hit rate."""
    close = bars["close"]
    r_next, forecast = log_returns(close).shift(-1), ar_forecast(close)
    usable = (
        (pd.DatetimeIndex(bars[EVENT_TIME]) >= start)
        & forecast.notna().to_numpy()
        & r_next.notna().to_numpy()
    )
    f, r = forecast[usable].to_numpy(), r_next[usable].to_numpy()
    return [
        [asset, "AR(5) out-of-sample R-squared vs zero", 1.0 - float(np.sum((r - f) ** 2) / np.sum(r**2))],
        [asset, "AR(5) hit rate", float(np.mean(np.sign(f) == np.sign(r)))],
    ]


def moment_rows(asset: str, bars: pd.DataFrame, start: pd.Timestamp) -> list[list[object]]:
    """Rank correlation of 60-day skewness and kurtosis with the next 5-day return."""
    close = bars["close"]
    ahead = (np.log(close).shift(-5) - np.log(close)).to_numpy()
    window = log_returns(close).rolling(MOMENT_WINDOW)
    rows = []
    for name, series in (("skewness", window.skew()), ("excess kurtosis", window.kurt())):
        ok = (pd.DatetimeIndex(bars[EVENT_TIME]) >= start) & series.notna().to_numpy() & np.isfinite(ahead)
        corr = float(sps.spearmanr(series[ok], ahead[ok])[0])
        rows.append([asset, f"60-day {name} vs next 5-day return (rank corr)", corr])
    return rows


def predictability_rows(asset: str, bars: pd.DataFrame, start: pd.Timestamp) -> list[list[object]]:
    """Is direction or tail shape predictable? AR skill plus the skewness and kurtosis correlations."""
    return ar_skill_rows(asset, bars, start) + moment_rows(asset, bars, start)


def deleveraged_rows(
    inputs: Inputs, judged: list[Judged], returns: pd.DataFrame, rules: dict | None = None
) -> list[list[object]]:
    """For each risk reducer, the candidate scaled down to the same average exposure (the diagnostic)."""
    start = returns.index.min()
    rows = []
    for item in judged:
        if not item.risk_reducer:
            continue
        name = item.verdict.name
        held = variant_leg(name, inputs, COSTS, rules=rules).held.reindex(returns.index).mean()
        base = variant_leg(CANDIDATE, inputs, COSTS, rules=rules).held.reindex(returns.index).mean()
        scaled = variant_leg(CANDIDATE, inputs, COSTS, float(held / base), rules).returns
        scaled = scaled[scaled.index >= start].reindex(returns.index)
        rows.append(
            [
                f"{CANDIDATE} scaled to {name}'s average exposure ({held / base:.2f}x)",
                annualized_sharpe(scaled, PER_YEAR),
                annual_vol(scaled),
                max_drawdown(scaled),
                cagr(scaled),
            ]
        )
        rows.append([name, *rows_for(returns[name])])
    return rows


def rows_for(series: pd.Series) -> list[float]:
    """Sharpe, annual volatility, maximum drawdown and CAGR of a return series."""
    return [annualized_sharpe(series, PER_YEAR), annual_vol(series), max_drawdown(series), cagr(series)]


def decision_text(judged: list[Judged]) -> str:
    """The pre-registered outcome in words."""
    replacing = [j.verdict.name for j in judged if j.verdict.qualifies]
    reducing = [j.verdict.name for j in judged if j.risk_reducer]
    if not replacing and not reducing:
        return (
            "**No variant meets either rule; nothing changes.** The result is negative: neither better "
            "variance forecasts, tail-shape signals, a PCA factor nor an AR forecast met the "
            "pre-registered bars."
        )
    parts = []
    if replacing:
        parts.append("meet the replacement rule: " + ", ".join(f"`{n}`" for n in replacing))
    if reducing:
        parts.append("meet the risk-reducer rule: " + ", ".join(f"`{n}`" for n in reducing))
    return (
        "**Variants that " + "; ".join(parts) + ".** Each could be a third shadow paper account if the owner "
        "agrees; none has a holdout to pass (2025+ was read for its closest relatives), so forward paper "
        "trading is its only further evidence."
    )


def diagnostic_text(
    inputs: Inputs, judged: list[Judged], returns: pd.DataFrame, rules: dict | None = None
) -> str:
    """The comparison of each risk reducer with the candidate scaled to the same average exposure."""
    rows = deleveraged_rows(inputs, judged, returns, rules)
    if not rows:
        return "No variant met the risk-reducer rule, so there is nothing to compare."
    return (
        "A variant that lowers volatility by holding less is not a better forecast. Each risk reducer is "
        "shown beside the candidate scaled down to the same average exposure:\n\n"
        + markdown_table(["strategy", "Sharpe", "annual vol", "max DD", "CAGR"], rows)
    )


def moments_report(store: Store, _args: argparse.Namespace) -> str:
    """All six pre-registered variants on pre-2025 daily bars."""
    frames = {}
    for product, dataset in DATASETS.items():
        frames[product] = training(store.read(dataset))
        frames[product][EVENT_TIME] = pd.to_datetime(frames[product][EVENT_TIME])
    start = frames["LTC-USD"][EVENT_TIME].min()
    inputs = prepare(frames)
    returns = variant_returns(inputs, start)
    judged = judge_all(returns)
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
    quality = [row for a in ASSETS for row in variance_rows(a, inputs.bars[a], start)]
    predictable = [row for a in ASSETS for row in predictability_rows(a, inputs.bars[a], start)]
    return "\n\n".join(
        [
            "# Moments study: variance models, tail shape, PCA and AR",
            "Generated by `lab research moments`. Pre-registered in "
            "`docs/research/preregistration-moments.md` before any variant was run. "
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
            diagnostic_text(inputs, judged, returns),
            "## Context: volatility forecasts vs the next day's range (QLIKE vs base; below 1 is better)",
            markdown_table(
                ["asset", "forecaster", "QLIKE ratio", "rank corr with next-day range volatility"], quality
            ),
            "## Context: is direction or tail shape predictable?",
            markdown_table(["asset", "measure", "value"], predictable),
            "## Sharpe by calendar year",
            markdown_table(["year", *returns.columns], yearly_rows(returns)),
        ]
    )
