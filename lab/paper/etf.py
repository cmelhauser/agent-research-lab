"""The diversifier ETF paper account: the three confirmed sleeves, equally weighted, as one simulated account.

Follows `defensive-trend`, `faber-4` and `managed-futures` (see lab/research/diversifiers.py) with a third
of the capital in each. It works on end-of-day total-return bars (Yahoo adjusted closes), so dividends and
T-bill interest are counted. It decides at most once per new trading day. The 200-day rule is read one bar
before the newest closed bar and earned from the newest bar, the same lag as the backtest (seen at one
close, acted on at the next). Turnover is charged the fee plus slippage per side. Holdings are kept as
weights; no orders are sent and no prices are quoted live. Logs are append-only under
`paper/diversifier-etf/`.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data import yahoo
from lab.data.http import HttpClient
from lab.data.store import Store
from lab.paper.report import DRIFT_LIMIT
from lab.paper.runner import START_EQUITY, append, append_dated, folder, read_log
from lab.paper.shadow import ShadowResult, waiting
from lab.research.diversifiers import CASH, DATASET, RULES, SLEEVES, TREND_DAYS, load_prices, sleeve_returns
from lab.research.report import markdown_table

RULE = "diversifier-etf"
TICKERS = tuple(sorted({ticker for rule in RULES.values() for ticker, _, _ in rule} | {CASH}))
MIN_TRADE = 0.001  # weight changes smaller than this are skipped


@dataclass
class EtfState:
    """The persistent account: equity and the weights it held after the last decision."""

    rule: str
    start_date: str
    start_equity: float
    equity: float
    weights: dict[str, float] = field(default_factory=lambda: {CASH: 1.0})
    last_bar: str | None = None
    last_decision: str | None = None


class Decision(NamedTuple):
    """The newest closed bar, the return since the previous bar and the target weights."""

    latest: pd.Timestamp
    prices: dict[str, pd.Series]
    targets: dict[str, float]


def load_state(path: Path) -> EtfState | None:
    """The saved state, or None before the first run."""
    file = path / "state.json"
    return EtfState(**json.loads(file.read_text(encoding="utf-8"))) if file.exists() else None


def save_state(path: Path, state: EtfState) -> None:
    """Write the state atomically."""
    path.mkdir(parents=True, exist_ok=True)
    tmp = path / "state.json.tmp"
    tmp.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")
    tmp.replace(path / "state.json")


def expected_bar(today: pd.Timestamp) -> pd.Timestamp:
    """The most recent weekday before `today` (the newest bar a normal trading week would have)."""
    day = today - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def refresh_prices(store: Store, client: HttpClient, now: datetime) -> dict[str, pd.Series]:
    """Fetch every ticker's bars into the store and return their adjusted closes."""
    for ticker in TICKERS:
        store.write(DATASET.format(ticker), yahoo.yahoo_daily(client, ticker, now), yahoo.KEY)
    return {ticker: load_prices(store, ticker) for ticker in TICKERS}


def target_weights(prices: dict[str, pd.Series], latest: pd.Timestamp) -> dict[str, float]:
    """Equal thirds over the sleeves; a trend asset whose 200-day rule is off goes to T-bills.

    The rule is read at the bar before `latest`, the backtest's lag.
    """
    targets: dict[str, float] = {}
    for sleeve in SLEEVES:
        for ticker, weight, trend in RULES[sleeve]:
            history = prices[ticker][prices[ticker].index < latest]
            on = (not trend) or bool(history.iloc[-1] > history.iloc[-TREND_DAYS:].mean())
            held = ticker if on else CASH
            targets[held] = targets.get(held, 0.0) + weight / len(SLEEVES)
    return targets


def decide(prices: dict[str, pd.Series], today: pd.Timestamp) -> Decision | str:
    """The newest closed bar (before `today`) and the target weights, or why there are none."""
    closed = {t: p[p.index < today] for t, p in prices.items()}
    if any(len(p) <= TREND_DAYS for p in closed.values()):
        return "not enough price history yet"
    latest = min(p.index[-1] for p in closed.values())
    if latest < expected_bar(today) - timedelta(days=4):
        return "the price data is stale"
    return Decision(latest, closed, target_weights(closed, latest))


def settle(state: EtfState, decision: Decision) -> None:
    """Earn each held asset's total return from the last bar to the newest: equity and weights both move."""
    if state.last_bar is None:
        return
    before = pd.Timestamp(state.last_bar, tz="UTC")
    grown = {
        t: w * decision.prices[t].asof(decision.latest) / decision.prices[t].asof(before)
        for t, w in state.weights.items()
    }
    total = sum(grown.values())
    state.equity *= total
    state.weights = {t: g / total for t, g in grown.items()}


def rebalance_to(
    state: EtfState, targets: dict[str, float], costs: tuple[float, float]
) -> list[tuple[str, float]]:
    """Trade the weights to the targets (after drifting with the market); returns the weight changes."""
    drifted = state.weights
    changes = [
        (t, targets.get(t, 0.0) - drifted.get(t, 0.0))
        for t in sorted(set(targets) | set(drifted))
        if abs(targets.get(t, 0.0) - drifted.get(t, 0.0)) >= MIN_TRADE
    ]
    state.equity *= 1.0 - sum(abs(change) for _, change in changes) * sum(costs) / 1e4
    state.weights = {t: w for t, w in targets.items() if w > 0.0}
    return changes


def run_etf(
    root: Path, store: Store, client: HttpClient, now: datetime, costs: tuple[float, float]
) -> ShadowResult:
    """Make today's decision for the diversifier ETF account if there is a new trading day to act on."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    day, path = f"{today:%Y-%m-%d}", folder(root, RULE)
    state = load_state(path) or EtfState(RULE, day, START_EQUITY, START_EQUITY)
    if state.last_decision == day:
        return waiting("already decided today")
    if state.last_bar and pd.Timestamp(state.last_bar, tz="UTC") >= expected_bar(today):
        return waiting("no new trading day yet")
    decision = decide(refresh_prices(store, client, now), today)
    if isinstance(decision, str):
        return waiting(decision)
    if state.last_bar == f"{decision.latest:%Y-%m-%d}":
        # A holiday, or Yahoo has not posted the newest bar yet. Do not mark the day as decided: the next
        # hourly run asks again, so a late bar is picked up on the day it arrives and not a bar later.
        return waiting("no new trading day yet")
    settle(state, decision)
    changes = rebalance_to(state, decision.targets, costs)
    state.last_bar, state.last_decision = f"{decision.latest:%Y-%m-%d}", day
    for ticker, change in changes:
        append(path, "trades.jsonl", {"date": day, "asset": ticker, "weight_change": change})
    row = {"date": day, "bar": state.last_bar, "equity": state.equity, "weights": state.weights}
    append_dated(path, "equity.jsonl", row)
    save_state(path, state)
    return ShadowResult("decided", state.weights, {}, state.equity, [])


def backtest_returns(store: Store) -> pd.Series:
    """The equal-weight average of the three sleeves' daily backtest returns on trading days."""
    prices = {t: load_prices(store, t) for t in TICKERS}
    return pd.concat([sleeve_returns(prices, name) for name in SLEEVES], axis=1).mean(axis=1)


def gaps_to_backtest(store: Store, equity: pd.DataFrame) -> np.ndarray:
    """Paper equity relative to the sleeves' backtest from the first logged bar, per logged day."""
    returns = backtest_returns(store)
    first = pd.Timestamp(equity["bar"].iloc[0], tz="UTC")
    expected = (1.0 + returns[returns.index > first]).cumprod()
    expected.loc[first] = 1.0
    expected = expected.sort_index() * float(equity["equity"].iloc[0])
    bars = pd.to_datetime(equity["bar"], utc=True)
    return equity["equity"].to_numpy() / expected.reindex(bars).ffill().to_numpy() - 1.0


def etf_report(root: Path, store: Store, _costs: Costs) -> str:
    """Equity, trades, holdings and tracking against the sleeves' backtest."""
    path = folder(root, RULE)
    state, rows = load_state(path), read_log(path, "equity.jsonl")
    if state is None or len(rows) < 2:
        return f"# Paper trading: {RULE}\n\nNot enough days yet ({len(rows)} logged). Check back tomorrow."
    equity = pd.DataFrame(rows)
    gap = gaps_to_backtest(store, equity)
    finite = gap[np.isfinite(gap)]
    worst = float(np.abs(finite).max()) if finite.size else 0.0
    flag = "DRIFT: investigate" if worst > DRIFT_LIMIT else "tracking the backtest"
    last = float(equity["equity"].iloc[-1])
    held = ", ".join(f"{t} {w:.0%}" for t, w in sorted(state.weights.items()))
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", len(equity)],
            ["equity (USD)", last],
            ["return since start", last / state.start_equity - 1.0],
            ["trades", len(read_log(path, "trades.jsonl"))],
            ["holdings", held],
            ["latest gap to backtest", float(gap[-1])],
            ["largest gap to backtest", worst],
        ],
    )
    intro = f"Started {state.start_date} with {state.start_equity:,.0f} USD. Status: **{flag}**."
    return f"# Paper trading: {RULE}\n\n{intro}\n\n{table}"
