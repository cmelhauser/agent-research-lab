"""Stress tests of the pre-selected classical rule, on training data only (the holdout is already spent).

These are sensitivity checks, not a search: the rule stays `sma100+voltarget`. They ask whether the
result survives higher costs, nearby parameters and a rebalance band, and how uncertain the improvement
over buy and hold is (a block bootstrap of the daily returns).
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR, TARGET_VOL, cagr, sma_trend, vol_target
from lab.research.report import markdown_table
from lab.research.split import training

BASE_COSTS = Costs(5.0, 5.0)
COST_LEVELS = (10.0, 20.0, 40.0, 80.0)  # total bps per side
WINDOWS = (50, 75, 100, 125, 150, 200)
TARGETS = (0.3, 0.4, 0.5, 0.6)
BANDS = (0.0, 0.05, 0.10, 0.25)
BLOCK = 20
RESAMPLES = 2000


class Stats(NamedTuple):
    """Headline numbers for one variant."""

    sharpe: float
    cagr: float
    max_dd: float
    trades: int


def rule(close: pd.Series, window: int = 100, target: float = TARGET_VOL) -> pd.Series:
    """The candidate rule with adjustable parameters."""
    return sma_trend(close, window) * vol_target(close, target)


def banded(position: pd.Series, band: float) -> pd.Series:
    """Change the held position only if the target moves by `band` or more, or goes to or from flat."""
    held, out = 0.0, []
    for target in position.to_numpy():
        if target == 0.0 or held == 0.0 or abs(target - held) >= band:
            held = float(target)
        out.append(held)
    return pd.Series(out, index=position.index)


def evaluate(bars: pd.DataFrame, position: pd.Series, costs: Costs) -> Stats:
    """Backtest one position series."""
    result = backtest(bars, position, costs)
    return Stats(
        annualized_sharpe(result.returns, PER_YEAR),
        cagr(result.returns),
        max_drawdown(result.returns),
        result.trades,
    )


def cost_table(bars: pd.DataFrame) -> list[list]:
    """The rule and buy and hold as costs rise (total bps per side)."""
    close = bars["close"]
    rows = []
    for level in COST_LEVELS:
        costs = Costs(level / 2, level / 2)
        mine, held = (
            evaluate(bars, rule(close), costs),
            evaluate(bars, pd.Series(1.0, index=bars.index), costs),
        )
        rows.append([level, mine.sharpe, mine.cagr, mine.max_dd, mine.trades, held.sharpe, held.max_dd])
    return rows


def neighbour_table(bars: pd.DataFrame) -> list[list]:
    """Sharpe and drawdown across nearby SMA windows and volatility targets."""
    close = bars["close"]
    rows = []
    for window in WINDOWS:
        cells = [evaluate(bars, rule(close, window, target), BASE_COSTS) for target in TARGETS]
        rows.append([window, *(f"{c.sharpe:.2f} / {c.max_dd:.0%}" for c in cells)])
    return rows


def band_table(bars: pd.DataFrame) -> list[list]:
    """The rule with a rebalance band that suppresses small daily changes."""
    base = rule(bars["close"])
    rows = []
    for band in BANDS:
        s = evaluate(bars, banded(base, band), BASE_COSTS)
        rows.append([band, s.sharpe, s.cagr, s.max_dd, s.trades])
    return rows


class Bootstrap(NamedTuple):
    """Uncertainty of the difference between the rule and buy and hold."""

    p_better_sharpe: float
    sharpe_diff_low: float
    sharpe_diff_high: float
    p_smaller_drawdown: float


def sharpe_rows(returns: np.ndarray) -> np.ndarray:
    """Annualised Sharpe of every row."""
    return returns.mean(axis=1) / returns.std(axis=1, ddof=1) * math.sqrt(PER_YEAR)


def drawdown_rows(returns: np.ndarray) -> np.ndarray:
    """Maximum drawdown of every row's compounded equity."""
    equity = np.cumprod(1.0 + returns, axis=1)
    return (1.0 - equity / np.maximum.accumulate(equity, axis=1)).max(axis=1)


def bootstrap(mine: np.ndarray, held: np.ndarray, seed: int = 1) -> Bootstrap:
    """Circular block bootstrap of the two daily return series, resampled together."""
    rng = np.random.default_rng(seed)
    n = len(mine)
    blocks = math.ceil(n / BLOCK)
    starts = rng.integers(0, n, size=(RESAMPLES, blocks))
    index = ((starts[:, :, None] + np.arange(BLOCK)[None, None, :]) % n).reshape(RESAMPLES, -1)[:, :n]
    a, b = mine[index], held[index]
    diff = sharpe_rows(a) - sharpe_rows(b)
    return Bootstrap(
        float((diff > 0).mean()),
        float(np.quantile(diff, 0.05)),
        float(np.quantile(diff, 0.95)),
        float((drawdown_rows(a) < drawdown_rows(b)).mean()),
    )


def stress_report(store: Store, _args: argparse.Namespace) -> str:
    """Cost, parameter, rebalance-band and bootstrap checks of sma100+voltarget on pre-2025 daily bars."""
    frame = training(store.read(DAILY))
    frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    mine = backtest(bars, rule(bars["close"]), BASE_COSTS).returns.to_numpy()
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0)).returns.to_numpy()
    boot = bootstrap(mine, held)
    return "\n\n".join(
        [
            "# Stress tests: sma100+voltarget (training data only)",
            f"Generated by `lab research classical-stress`. {len(bars)} daily Coinbase bars before the 2025 "
            "holdout (already spent, so none of these checks may be used to retune the rule). These are "
            "sensitivity checks, not a search.",
            "## Costs (total bps per side, fee plus slippage)",
            markdown_table(
                ["bps", "Sharpe", "CAGR", "max DD", "trades", "B&H Sharpe", "B&H max DD"], cost_table(bars)
            ),
            "## Nearby parameters (Sharpe / max drawdown at 10 bps per side)",
            markdown_table(["SMA window", *(f"target vol {t:.0%}" for t in TARGETS)], neighbour_table(bars)),
            "## Rebalance band (smallest change in exposure worth trading)",
            markdown_table(["band", "Sharpe", "CAGR", "max DD", "trades"], band_table(bars)),
            f"## Block bootstrap ({RESAMPLES} resamples, {BLOCK}-day blocks) against buy and hold",
            f"Probability the rule's Sharpe beats buy and hold's: **{boot.p_better_sharpe:.2f}**. "
            f"90% interval for the Sharpe difference: {boot.sharpe_diff_low:+.2f} to "
            f"{boot.sharpe_diff_high:+.2f}. Probability its maximum drawdown is smaller: "
            f"**{boot.p_smaller_drawdown:.2f}**.",
        ]
    )
