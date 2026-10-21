"""Paper-trading report: how the simulated account is doing, and whether it tracks the backtest."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.data.store import EVENT_TIME, Store
from lab.paper.runner import folder, load_state, read_log
from lab.research.classical import CANDIDATE, DAILY, rules
from lab.research.report import markdown_table

DRIFT_LIMIT = 0.02  # a gap of two percentage points between paper and backtest equity is flagged


def expected_path(after: pd.Series) -> pd.Series:
    """Backtested equity per $1 at the start of each day, plus the start of the day after the last bar.

    A paper row is logged near the start of its day, before that day's own return. The day after the newest
    closed bar has no bar yet, but the paper account has already earned that bar's return, so the path
    must include it.
    """
    grown = (1.0 + after).cumprod()
    path = grown.shift(1, fill_value=1.0)
    if len(grown):
        path.loc[grown.index[-1] + pd.Timedelta(days=1)] = grown.iloc[-1]
    return path


def backtest_equity(frame: pd.DataFrame, costs: Costs, start: pd.Timestamp, rule: str) -> pd.Series:
    """The rule's backtested equity per $1 on each day from `start`, before that day's own return."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    returns = backtest(bars, rules(bars["close"])[rule], costs).returns
    after = returns[returns.index >= start]
    return expected_path(after)


def tracking_gaps(equity: pd.DataFrame, expected: pd.Series) -> np.ndarray:
    """Paper equity relative to the backtest's, per logged day (NaN where the backtest has no bars yet)."""
    aligned = expected.reindex(equity["day"]).ffill().to_numpy()
    return equity["equity"].to_numpy() / aligned - 1.0


def drift_report(root: Path, store: Store, costs: Costs) -> str:
    """A plain-text report of equity, position, trades and tracking against the backtest and buy and hold."""
    path = folder(root)
    state, rows = load_state(path), read_log(path, "equity.jsonl")
    if state is None or len(rows) < 2:
        return (
            f"# Paper trading: {CANDIDATE}\n\nNot enough days yet ({len(rows)} logged). Check back tomorrow."
        )
    equity = pd.DataFrame(rows)
    equity["day"] = pd.to_datetime(equity["date"], utc=True)
    expected = (
        backtest_equity(store.read(DAILY), costs, equity["day"].iloc[0], CANDIDATE) * state.start_equity
    )
    expected.index = expected.index.normalize()
    gap = tracking_gaps(equity, expected)
    finite = gap[np.isfinite(gap)]
    worst = float(np.abs(finite).max()) if finite.size else 0.0
    flag = "DRIFT: investigate" if worst > DRIFT_LIMIT else "tracking the backtest"
    last = equity.iloc[-1]
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", len(equity)],
            ["equity (USD)", float(last["equity"])],
            ["return since start", float(last["equity"] / state.start_equity - 1.0)],
            ["buy and hold since start", float(last["price"] / equity["price"].iloc[0] - 1.0)],
            ["current exposure", float(last["target"])],
            ["trades", len(read_log(path, "trades.jsonl"))],
            ["latest gap to backtest", float(gap[-1])],
            ["largest gap to backtest", worst],
        ],
    )
    intro = f"Started {state.start_date} with {state.start_equity:,.0f} USD. Status: **{flag}**."
    return f"# Paper trading: {CANDIDATE}\n\n{intro}\n\n{table}"
