"""The sol-trend paper account: SOL-USD, long or flat on the shadow candidate's averaged-window rule.

A simulated spot account next to the others: one asset, one sub-account, the same fee and slippage model. The
rule is the 50/100/150/200-day averaged trend times the 40% volatility target on Coinbase's daily SOL-USD
bars, decided at most once per UTC day from closed bars, with the fill at the live ticker. `sol-trend` was
confirmed alone by its one-shot holdout but failed the ensemble check (docs/research/results/
altcoins-holdout.md), so this account is for observation: the swarm does not give it a vote. Logs append under
`paper/sol-trend/`. No orders are sent.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data.http import HttpClient
from lab.data.store import EVENT_TIME, Store
from lab.paper.broker import rebalance
from lab.paper.report import DRIFT_LIMIT, expected_path, tracking_gaps
from lab.paper.runner import (
    START_EQUITY,
    Result,
    State,
    append,
    append_dated,
    folder,
    live_price,
    load_state,
    read_log,
    refresh_daily,
    save_state,
)
from lab.research.improve import run_leg
from lab.research.portfolio import ensemble_rule
from lab.research.report import markdown_table

RULE = "sol-trend"
PRODUCT = "SOL-USD"
DATASET = "coinbase/candles/SOL-USD/86400"


def run_sol(
    root: Path, store: Store, client: HttpClient, now: datetime, costs: tuple[float, float]
) -> Result:
    """Make today's SOL decision if it hasn't been made yet."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    path, day = folder(root, RULE), f"{today:%Y-%m-%d}"
    state = load_state(path) or State(RULE, day, START_EQUITY, START_EQUITY, 0.0)
    if state.last_decision == day:
        return Result("already decided today", None, None, None, None)
    frame = refresh_daily(store, client, now, PRODUCT, DATASET)
    frame = frame[frame[EVENT_TIME] < today].sort_values(EVENT_TIME).reset_index(drop=True)
    if frame.empty or frame[EVENT_TIME].iloc[-1] != today - timedelta(days=1):
        return Result("yesterday's candle is not available yet", None, None, None, None)
    target = float(ensemble_rule(frame["close"]).iloc[-1])
    price = live_price(client, PRODUCT)
    account = state.account()
    fill = rebalance(account, min(max(target, 0.0), 1.0), price, *costs)
    state.cash, state.btc, state.last_decision = account.cash, account.btc, day
    if fill:
        append(path, "trades.jsonl", {"date": day, **fill._asdict()})
    row = {
        "date": day,
        "price": price,
        "target": target,
        "coin": account.btc,
        "cash": account.cash,
        "equity": account.equity(price),
    }
    append_dated(path, "equity.jsonl", row)
    save_state(path, state)
    return Result("decided", target, price, row["equity"], fill)


def gaps_to_backtest(store: Store, costs: Costs, state: State, equity: pd.DataFrame) -> np.ndarray:
    """Paper equity relative to the rule's backtest on the same bars, per logged day."""
    frame = store.read(DATASET)
    frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    returns = run_leg(frame, ensemble_rule, costs).returns
    after = returns[returns.index >= equity["day"].iloc[0]]
    expected = expected_path(after) * state.start_equity
    expected.index = expected.index.normalize()
    return tracking_gaps(equity, expected)


def sol_report(root: Path, store: Store, costs: Costs) -> str:
    """Equity, position, trades and tracking against the backtest and SOL buy and hold."""
    path = folder(root, RULE)
    state, rows = load_state(path), read_log(path, "equity.jsonl")
    if state is None or len(rows) < 2:
        return f"# Paper trading: {RULE}\n\nNot enough days yet ({len(rows)} logged). Check back tomorrow."
    equity = pd.DataFrame(rows)
    equity["day"] = pd.to_datetime(equity["date"], utc=True)
    gap = gaps_to_backtest(store, costs, state, equity)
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
            ["SOL buy and hold since start", float(last["price"] / equity["price"].iloc[0] - 1.0)],
            ["current exposure", float(last["target"])],
            ["trades", len(read_log(path, "trades.jsonl"))],
            ["latest gap to backtest", float(gap[-1])],
            ["largest gap to backtest", worst],
        ],
    )
    intro = f"Started {state.start_date} with {state.start_equity:,.0f} USD. Status: **{flag}**."
    return f"# Paper trading: {RULE}\n\n{intro}\n\n{table}"
