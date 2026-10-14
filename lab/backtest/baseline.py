"""Baseline strategies: each ICT signal, held for a fixed number of bars.

These exist to give the harness something real to measure and to set the bar a
trained agent has to beat. They are not tuned.
"""

from __future__ import annotations

from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import BacktestResult, Costs, backtest, fold_win_share
from lab.backtest.metrics import (
    annualized_sharpe,
    deflated_sharpe,
    max_drawdown,
    min_track_record,
    probabilistic_sharpe,
    sharpe,
)
from lab.backtest.pbo import Pbo, pbo_cscv
from lab.errors import DataError
from lab.features.ict import ict_features
from lab.research.signals import direction_signals

HOLDS = (1, 4, 12)
FOLDS = 8
YEAR_HOURS = 24 * 365


def signal_hold(signal: pd.Series, hold: int) -> pd.Series:
    """Enter in a signal's direction at its bar and keep it for `hold` bars (or until reversed)."""
    if hold < 1:
        raise DataError("hold must be at least one bar")
    if hold == 1:
        return signal.astype(float)
    return signal.replace(0, np.nan).ffill(limit=hold - 1).fillna(0.0).astype(float)


def periods_per_year(bars: pd.DataFrame) -> float:
    """Bars per year, from the median bar spacing."""
    step = bars["event_time"].diff().median()
    return pd.Timedelta(hours=YEAR_HOURS) / step


class Row(NamedTuple):
    """One strategy's validation summary."""

    name: str
    sharpe_annual: float
    psr: float
    dsr: float
    max_drawdown: float
    trades: int
    fold_wins: float
    min_trl_bars: float


class Context(NamedTuple):
    """What a result is judged against: bar frequency and how many things were tried."""

    per_year: float
    n_trials: int
    trial_variance: float


def assess(name: str, result: BacktestResult, benchmark: pd.Series, context: Context) -> Row:
    """Summarise a backtest result against buy-and-hold and the trial count."""
    r = result.returns
    return Row(
        name,
        annualized_sharpe(r, context.per_year),
        probabilistic_sharpe(r),
        deflated_sharpe(r, context.n_trials, context.trial_variance),
        max_drawdown(r),
        result.trades,
        fold_win_share(r, benchmark, FOLDS),
        min_track_record(r),
    )


def run_variants(bars: pd.DataFrame, costs: Costs, scan_trials: int) -> tuple[list[Row], Pbo, pd.DataFrame]:
    """Every signal at every hold, plus buy-and-hold, deflated by the whole search."""
    signals = direction_signals(ict_features(bars), bars["close"])
    results = {
        f"{name} hold={hold}": backtest(bars, signal_hold(signals[name], hold), costs)
        for name in signals
        for hold in HOLDS
    }
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    matrix = pd.DataFrame({k: v.returns.to_numpy() for k, v in results.items()})
    trials = scan_trials + len(results)
    variance = float(np.var([sharpe(matrix[c]) for c in matrix], ddof=1))
    per_year = periods_per_year(bars)
    context = Context(per_year, trials, variance)
    rows = [assess(k, v, held.returns, context) for k, v in results.items()]
    rows.append(assess("buy and hold", held, held.returns, Context(per_year, 1, 0.0)))
    return rows, pbo_cscv(matrix.to_numpy()), matrix
