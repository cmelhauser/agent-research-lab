"""Classical, low-parameter long/flat rules on Coinbase daily bars: the trial count is small on purpose.

The ICT agents tried hundreds of variants over two years, which no test can separate from luck. This study
instead pre-registers ten textbook rules (trend filters, time-series momentum, volatility targeting and
combinations), runs them over the whole pre-2025 history (9.4 years), and charges all ten to the Deflated
Sharpe. The holdout is untouched. The rules go long or flat only, because a US spot account cannot short.
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import (
    annualized_sharpe,
    deflated_sharpe,
    max_drawdown,
    probabilistic_sharpe,
    sharpe,
)
from lab.backtest.pbo import pbo_cscv
from lab.data.store import EVENT_TIME, Store
from lab.research.report import markdown_table
from lab.research.split import training
from lab.research.thresholds import alpha_t_stats

DAILY = "coinbase/candles/BTC-USD/86400"
PER_YEAR = 365.0
TARGET_VOL = 0.40  # annual volatility the sizing rule aims for
VOL_WINDOW = 30
DSR_CUT = 0.75  # calibrated in docs/research/acceptance-bar.md
TREND_WINDOWS = (50, 100, 200)
MOMENTUM_WINDOWS = (30, 90, 180)


class Rule(NamedTuple):
    """One pre-registered strategy."""

    name: str
    position: str  # human description


def sma_trend(close: pd.Series, window: int) -> pd.Series:
    """Long (1) when the close is above its trailing mean, otherwise flat (0)."""
    return (close > close.rolling(window).mean()).astype(float)


def momentum(close: pd.Series, window: int) -> pd.Series:
    """Long when the trailing return over `window` days is positive."""
    return (close / close.shift(window) - 1.0 > 0).astype(float)


def vol_target(close: pd.Series) -> pd.Series:
    """Exposure that targets `TARGET_VOL`, capped at 1, from trailing realised volatility."""
    realised = np.log(close).diff().rolling(VOL_WINDOW).std() * math.sqrt(PER_YEAR)
    return (TARGET_VOL / realised).clip(upper=1.0).fillna(0.0)


def rules(close: pd.Series) -> dict[str, pd.Series]:
    """Every pre-registered rule's target position (decided at each day's close)."""
    out = {f"sma{n}": sma_trend(close, n) for n in TREND_WINDOWS}
    out |= {f"mom{n}": momentum(close, n) for n in MOMENTUM_WINDOWS}
    out["voltarget"] = vol_target(close)
    out |= {f"sma{n}+voltarget": sma_trend(close, n) * vol_target(close) for n in TREND_WINDOWS}
    return out


class Row(NamedTuple):
    """Summary statistics of one strategy."""

    name: str
    sharpe_annual: float
    dsr: float
    max_drawdown: float
    cagr: float
    exposure: float
    trades: int
    alpha_t: float
    years_beating: str


def cagr(returns: pd.Series) -> float:
    """Compound annual growth rate of a daily return series."""
    growth = float((1.0 + returns.fillna(0.0)).prod())
    return growth ** (PER_YEAR / max(len(returns), 1)) - 1.0 if growth > 0 else -1.0


def years_beating(returns: pd.Series, benchmark: pd.Series) -> str:
    """Calendar years in which the strategy's Sharpe beats buy and hold's, as 'wins/years'."""
    by_year = returns.groupby(returns.index.year)
    bench_year = benchmark.groupby(benchmark.index.year)
    wins = sum(sharpe(by_year.get_group(y)) > sharpe(bench_year.get_group(y)) for y in by_year.groups)
    return f"{wins}/{len(by_year.groups)}"


def study(close_frame: pd.DataFrame, costs: Costs) -> tuple[list[Row], float, pd.DataFrame]:
    """Run every rule and buy and hold; returns rows (buy and hold last), PBO, and the returns matrix."""
    bars = close_frame.reset_index(drop=True)
    series = rules(bars["close"])
    results = {name: backtest(bars, pos, costs) for name, pos in series.items()}
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    matrix = pd.DataFrame({name: r.returns for name, r in results.items()})
    benchmark = held.returns
    variance = max(float(np.var([sharpe(matrix[c]) for c in matrix], ddof=1)), 1.0 / len(matrix))
    rows = [summarise(name, results[name], benchmark, len(results), variance) for name in matrix]
    rows.append(summarise("buy and hold", held, benchmark, 1, 0.0))
    pbo = pbo_cscv(matrix.to_numpy(), 16).pbo
    return rows, pbo, matrix


def summarise(name: str, result, benchmark: pd.Series, n_trials: int, variance: float) -> Row:
    """One strategy's row."""
    r = result.returns
    return Row(
        name,
        annualized_sharpe(r, PER_YEAR),
        deflated_sharpe(r, n_trials, variance) if n_trials > 1 else probabilistic_sharpe(r),
        max_drawdown(r),
        cagr(r),
        result.exposure,
        result.trades,
        float(alpha_t_stats(r.to_numpy()[None, :], benchmark.to_numpy())[0])
        if name != "buy and hold"
        else 0.0,
        years_beating(r, benchmark) if name != "buy and hold" else "-",
    )


def verdict_for(rows: list[Row]) -> str:
    """Which rules clear all three bars (Deflated Sharpe, Sharpe and drawdown against buy and hold)."""
    hold = rows[-1]
    keepers = [
        r.name
        for r in rows[:-1]
        if r.dsr >= DSR_CUT
        and r.sharpe_annual >= hold.sharpe_annual
        and r.max_drawdown <= hold.max_drawdown / 2
    ]
    if keepers:
        return "Rules that clear all three bars: " + ", ".join(keepers) + "."
    return "**No rule clears all three bars.**"


def classical_report(store: Store, args: argparse.Namespace) -> str:
    """Ten pre-registered rules over the full pre-holdout daily history, deflated for ten trials."""
    frame = training(store.read(DAILY))
    frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    rows, pbo, _ = study(frame.set_index(EVENT_TIME, drop=False), Costs(args.fee_bps, args.slippage_bps))
    first, last = frame[EVENT_TIME].min(), frame[EVENT_TIME].max()
    columns = [
        "rule",
        "Sharpe",
        "DSR",
        "max DD",
        "CAGR",
        "exposure",
        "trades",
        "alpha t",
        "years beating B&H",
    ]
    return "\n\n".join(
        [
            "# Classical long/flat rules on Coinbase daily BTC",
            "Generated by `lab research classical`. "
            f"{len(frame)} daily bars, {first:%Y-%m-%d} to {last:%Y-%m-%d} (before the 2025 holdout). "
            "Ten rules were fixed in advance in `lab/research/classical.py` and all ten count as trials. "
            "Decisions at each close, fills at the next open, "
            f"{args.fee_bps:g} bps fee plus {args.slippage_bps:g} bps slippage per side. "
            "The Deflated Sharpe uses 10 trials (buy and hold shows its plain PSR). "
            f"The three bars: Deflated Sharpe at least {DSR_CUT}, Sharpe at least buy and hold's, "
            "and drawdown at most half of buy and hold's.",
            verdict_for(rows),
            f"Probability of backtest overfitting across the ten rules: **{pbo:.2f}**.",
            markdown_table(columns, [list(r) for r in sorted(rows, key=lambda r: r.dsr, reverse=True)]),
        ]
    )
