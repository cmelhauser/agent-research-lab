"""The shadow paper account: btc+eth-ensemble, run next to the incumbent's.

Half of the capital follows the averaged-window trend rule on BTC-USD and half on ETH-USD, each in its own
simulated spot sub-account. Like the incumbent's, it decides at most once per UTC day, from closed bars
only, and appends to an append-only log under `paper/btc-eth-ensemble/`. No orders are sent.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data.http import HttpClient
from lab.data.store import EVENT_TIME, Store
from lab.paper.broker import Account, Fill, rebalance
from lab.paper.report import DRIFT_LIMIT, expected_path, tracking_gaps
from lab.paper.runner import (
    START_EQUITY,
    append,
    append_dated,
    folder,
    live_price,
    read_log,
    refresh_daily,
    save_state,
)
from lab.research.classical import DAILY
from lab.research.portfolio import CANDIDATE, ETH_DAILY, candidate_returns, ensemble_rule
from lab.research.report import markdown_table

ASSETS = (("BTC-USD", DAILY), ("ETH-USD", ETH_DAILY))


def blank_legs() -> dict[str, dict[str, float]]:
    """Half of the starting capital in cash for each asset."""
    return {product: {"cash": START_EQUITY / len(ASSETS), "coin": 0.0} for product, _ in ASSETS}


@dataclass
class ShadowState:
    """The persistent shadow account: one cash and coin balance per asset."""

    rule: str
    start_date: str
    start_equity: float
    legs: dict[str, dict[str, float]] = field(default_factory=blank_legs)
    last_decision: str | None = None

    def account(self, product: str) -> Account:
        """The broker account for one asset."""
        leg = self.legs[product]
        return Account(leg["cash"], leg["coin"])


class ShadowResult(NamedTuple):
    """What one run did."""

    status: str
    targets: dict[str, float]
    prices: dict[str, float]
    equity: float | None
    fills: list[Fill]


def load_state(path: Path) -> ShadowState | None:
    """The saved state, or None before the first run."""
    file = path / "state.json"
    return ShadowState(**json.loads(file.read_text(encoding="utf-8"))) if file.exists() else None


def waiting(status: str) -> ShadowResult:
    """A run that did nothing."""
    return ShadowResult(status, {}, {}, None, [])


def todays_targets(
    store: Store, client: HttpClient, now: datetime, today: pd.Timestamp
) -> dict[str, float] | str:
    """Each asset's target exposure from closed bars, or the reason there isn't one yet."""
    targets: dict[str, float] = {}
    for product, dataset in ASSETS:
        frame = refresh_daily(store, client, now, product, dataset)
        frame = frame[frame[EVENT_TIME] < today].sort_values(EVENT_TIME).reset_index(drop=True)
        if frame.empty or frame[EVENT_TIME].iloc[-1] != today - timedelta(days=1):
            return f"yesterday's {product} candle is not available yet"
        targets[product] = float(ensemble_rule(frame["close"]).iloc[-1])
    return targets


def trade_legs(
    state: ShadowState, targets: dict[str, float], prices: dict[str, float], costs: tuple[float, float]
) -> list[tuple[str, Fill]]:
    """Trade each asset's sub-account to its target; returns the fills with their asset."""
    fills = []
    for product, _ in ASSETS:
        account = state.account(product)
        fill = rebalance(account, min(max(targets[product], 0.0), 1.0), prices[product], *costs)
        state.legs[product] = {"cash": account.cash, "coin": account.btc}
        if fill:
            fills.append((product, fill))
    return fills


def run_shadow(
    root: Path, store: Store, client: HttpClient, now: datetime, costs: tuple[float, float]
) -> ShadowResult:
    """Make today's shadow decision for both assets if it hasn't been made yet."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    day, path = f"{today:%Y-%m-%d}", folder(root, CANDIDATE)
    state = load_state(path) or ShadowState(CANDIDATE, day, START_EQUITY)
    if state.last_decision == day:
        return waiting("already decided today")
    targets = todays_targets(store, client, now, today)
    if isinstance(targets, str):
        return waiting(targets)
    prices = {product: live_price(client, product) for product, _ in ASSETS}
    fills = trade_legs(state, targets, prices, costs)
    for product, fill in fills:
        append(path, "trades.jsonl", {"date": day, "asset": product, **fill._asdict()})
    state.last_decision = day
    equity = sum(state.account(p).equity(prices[p]) for p, _ in ASSETS)
    append_dated(path, "equity.jsonl", {"date": day, "equity": equity, "prices": prices, "targets": targets})
    save_state(path, state)
    return ShadowResult("decided", targets, prices, equity, [fill for _, fill in fills])


def gaps_to_backtest(store: Store, costs: Costs, state: ShadowState, equity: pd.DataFrame) -> np.ndarray:
    """Paper equity relative to the candidate's backtest, per logged day."""
    returns = candidate_returns(store.read(DAILY), store.read(ETH_DAILY), costs)[CANDIDATE]
    after = returns[returns.index >= equity["day"].iloc[0]]
    expected = expected_path(after) * state.start_equity
    expected.index = expected.index.normalize()
    return tracking_gaps(equity, expected)


def shadow_report(root: Path, store: Store, costs: Costs) -> str:
    """Equity, trades and tracking against the backtest."""
    path = folder(root, CANDIDATE)
    state, rows = load_state(path), read_log(path, "equity.jsonl")
    if state is None or len(rows) < 2:
        return (
            f"# Paper trading: {CANDIDATE}\n\nNot enough days yet ({len(rows)} logged). Check back tomorrow."
        )
    equity = pd.DataFrame(rows)
    equity["day"] = pd.to_datetime(equity["date"], utc=True)
    gap = gaps_to_backtest(store, costs, state, equity)
    finite = gap[np.isfinite(gap)]
    worst = float(np.abs(finite).max()) if finite.size else 0.0
    flag = "DRIFT: investigate" if worst > DRIFT_LIMIT else "tracking the backtest"
    last = float(equity["equity"].iloc[-1])
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", len(equity)],
            ["equity (USD)", last],
            ["return since start", last / state.start_equity - 1.0],
            ["trades", len(read_log(path, "trades.jsonl"))],
            ["latest gap to backtest", float(gap[-1])],
            ["largest gap to backtest", worst],
        ],
    )
    intro = f"Started {state.start_date} with {state.start_equity:,.0f} USD. Status: **{flag}**."
    return f"# Paper trading: {CANDIDATE}\n\n{intro}\n\n{table}"
