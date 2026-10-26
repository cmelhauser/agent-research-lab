"""A vectorised bar backtester with fees, slippage and funding.

Timing: a strategy returns a target position per bar, decided with only the
information at that bar's close. The position is acquired at the *next* bar's
open and held through it. A position carried over from the previous bar earns
the overnight gap up to the open, and a change is made at the open, so every
fill happens after the decision it came from.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.metrics import sharpe
from lab.data.store import EVENT_TIME
from lab.errors import DataError, LookAheadError

MAX_LEVERAGE = 1.0
MATERIAL_TRADE = 0.05  # a position change smaller than this share of capital is resizing, not a trade
Strategy = Callable[[pd.DataFrame], pd.Series]


@dataclass(frozen=True)
class Costs:
    """Per-side trading costs in basis points of the notional traded."""

    fee_bps: float = 5.0
    slippage_bps: float = 5.0

    @property
    def per_side(self) -> float:
        """Total cost of trading one unit of notional, as a fraction."""
        return (self.fee_bps + self.slippage_bps) / 1e4


class BacktestResult(NamedTuple):
    """Per-bar net returns and simple activity statistics."""

    returns: pd.Series
    trades: int
    turnover: float
    exposure: float


def _validated(position: pd.Series, index: pd.Index) -> pd.Series:
    """The position series, checked to sit on exactly the bars' index."""
    if not position.index.equals(index):
        raise DataError("position must be indexed like the bars")
    values = position.to_numpy(float)
    if not np.isfinite(values).all():
        raise DataError("position contains non-finite values")
    if (np.abs(values) > MAX_LEVERAGE + 1e-9).any():
        raise DataError(f"position exceeds the maximum leverage of {MAX_LEVERAGE}")
    return position.astype(float)


def backtest(
    bars: pd.DataFrame, position: pd.Series, costs: Costs, funding: pd.Series | None = None
) -> BacktestResult:
    """Net return per bar of holding `position` (decided at each bar's close).

    `funding` is the perpetual funding rate per bar (a fraction): longs pay it
    when positive and shorts receive it.
    """
    position = _validated(position, bars.index)
    held = position.shift(1).fillna(0.0)
    previous = held.shift(1).fillna(0.0)
    gap = (bars["open"] / bars["close"].shift(1) - 1.0).fillna(0.0)
    intrabar = bars["close"] / bars["open"] - 1.0
    changed = (held - previous).abs()
    returns = previous * gap + held * intrabar - changed * costs.per_side
    if funding is not None:
        aligned = funding.reindex(bars.index)
        if len(funding) and aligned.isna().all():
            raise DataError("funding is indexed differently from the bars: none of it lines up")
        returns -= held * aligned.fillna(0.0)
    returns.index = pd.Index(bars[EVENT_TIME])
    return BacktestResult(
        returns, int((changed > MATERIAL_TRADE).sum()), float(changed.sum()), float((held != 0).mean())
    )


def assert_causal(strategy: Strategy, bars: pd.DataFrame, cuts: int = 40) -> None:
    """Raise if any position changes when the data after a cut-off is removed.

    A leak can only show in the positions just before a cut, so a sparse one needs many cuts to be seen.
    """
    full = strategy(bars)
    for cut in np.linspace(len(bars) // 4, len(bars) - 1, cuts).astype(int):
        part = strategy(bars.iloc[:cut].reset_index(drop=True))
        same = np.allclose(part.to_numpy(float), full.iloc[:cut].to_numpy(float), equal_nan=True)
        if not same:
            raise LookAheadError(f"the strategy's positions before bar {cut} depend on later bars")


def fold_win_share(strategy: pd.Series, benchmark: pd.Series, folds: int) -> float:
    """Share of contiguous folds where the strategy's Sharpe beats the benchmark's."""
    edges = np.linspace(0, len(strategy), folds + 1).astype(int)
    wins = [sharpe(strategy.iloc[a:b]) > sharpe(benchmark.iloc[a:b]) for a, b in pairwise(edges)]
    return float(np.mean(wins))
