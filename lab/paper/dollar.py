"""The dollar-weak paper account: BTC and ETH, long while the broad dollar index is below its average.

A third simulated account next to the incumbent's and the shadow's. Half of the capital is in each of BTC-USD
and ETH-USD (each in its own sub-account). On each coin the target exposure is the 40% volatility-target
exposure while the broad dollar index (FRED DTWEXBGS, first releases, usable from `available_at`) is below its
own 100-observation average, and zero otherwise. It decides at most once per UTC day from closed bars and the
latest published index value, and logs append-only under `paper/dollar-weak/`. No orders are sent. The index
is refreshed from FRED when `FRED_API_KEY` is set; otherwise the stored values are used and the run says
how old they are.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data import macro
from lab.data.http import HttpClient
from lab.data.store import EVENT_TIME, Store
from lab.errors import DataError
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
from lab.paper.shadow import ASSETS, ShadowResult, ShadowState, load_state, trade_legs, waiting
from lab.research.ensemble import known_indicator
from lab.research.ensemble_two import below_average, filter_leg
from lab.research.moments import base_sigma, exposure
from lab.research.report import markdown_table

RULE = "dollar-weak"
DATASET = "fred/DTWEXBGS"
SERIES = "DTWEXBGS"
WINDOW = 100
REFRESH_DAYS = 30
MAX_STALE_DAYS = 21  # the newest published value may be this old before the account stops deciding


class Settings(NamedTuple):
    """Costs per side (fee and slippage in bps) and the FRED key ('' when there is none)."""

    costs: tuple[float, float]
    key: str = ""


def refresh_dollar(store: Store, client: HttpClient, key: str) -> None:
    """Fetch the latest index values (a short recent window) into the store when a FRED key is available."""
    if not key:
        return
    stored = store.read(DATASET)
    start = (stored[EVENT_TIME].max() - pd.Timedelta(days=REFRESH_DAYS)).strftime("%Y-%m-%d")
    fresh = macro.fred_series(client, SERIES, key, start)
    if len(fresh):
        store.write(DATASET, fresh, macro.FRED_KEY)


def dollar_flag(series: pd.DataFrame, today: pd.Timestamp) -> tuple[float, pd.Timestamp]:
    """1.0 while the index is below its average as known at the start of `today`, and the date of the latest
    value that was available then."""
    ordered = series.sort_values(EVENT_TIME).reset_index(drop=True)
    flag = known_indicator(pd.DatetimeIndex([today]), ordered, below_average(ordered, WINDOW)).iloc[0]
    latest = ordered[ordered["available_at"] <= today][EVENT_TIME].max()
    return float(flag), latest


def todays_targets(
    store: Store, client: HttpClient, now: datetime, today: pd.Timestamp, flag: float
) -> dict[str, float] | str:
    """Each coin's target exposure from closed bars and the dollar flag, or why there is none yet."""
    targets: dict[str, float] = {}
    for product, dataset in ASSETS:
        frame = refresh_daily(store, client, now, product, dataset)
        frame = frame[frame[EVENT_TIME] < today].sort_values(EVENT_TIME).reset_index(drop=True)
        if frame.empty or frame[EVENT_TIME].iloc[-1] != today - timedelta(days=1):
            return f"yesterday's {product} candle is not available yet"
        targets[product] = flag * float(exposure(base_sigma(frame["close"])).iloc[-1])
    return targets


class Inputs(NamedTuple):
    """What today's decision rests on."""

    flag: float
    latest: pd.Timestamp
    targets: dict[str, float]
    prices: dict[str, float]


def gather(store: Store, client: HttpClient, now: datetime, settings: Settings) -> Inputs | str:
    """The dollar flag, target exposures and live prices for today, or the reason there are none yet."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    try:
        refresh_dollar(store, client, settings.key)
    except DataError as e:
        print(f"paper dollar: could not refresh the dollar index ({e}); using stored values")
    flag, latest = dollar_flag(store.read(DATASET), today)
    age = (today - latest).days
    if age > MAX_STALE_DAYS:
        return (
            f"the dollar index is stale (newest value {latest:%Y-%m-%d}, {age} days old): not deciding on it"
        )
    targets = todays_targets(store, client, now, today, flag)
    if isinstance(targets, str):
        return targets
    return Inputs(flag, latest, targets, {product: live_price(client, product) for product, _ in ASSETS})


def run_dollar(
    root: Path, store: Store, client: HttpClient, now: datetime, settings: Settings
) -> ShadowResult:
    """Make today's decision for the dollar-weak account if it hasn't been made yet."""
    day = f"{pd.Timestamp(now).tz_convert('UTC'):%Y-%m-%d}"
    path = folder(root, RULE)
    state = load_state(path) or ShadowState(RULE, day, START_EQUITY)
    if state.last_decision == day:
        return waiting("already decided today")
    inputs = gather(store, client, now, settings)
    if isinstance(inputs, str):
        return waiting(inputs)
    fills = trade_legs(state, inputs.targets, inputs.prices, settings.costs)
    for product, fill in fills:
        append(path, "trades.jsonl", {"date": day, "asset": product, **fill._asdict()})
    state.last_decision = day
    equity = sum(state.account(p).equity(inputs.prices[p]) for p, _ in ASSETS)
    row = {
        "date": day,
        "equity": equity,
        "prices": inputs.prices,
        "targets": inputs.targets,
        "dollar_flag": inputs.flag,
        "dollar_latest": f"{inputs.latest:%Y-%m-%d}",
    }
    append_dated(path, "equity.jsonl", row)
    save_state(path, state)
    return ShadowResult("decided", inputs.targets, inputs.prices, equity, [fill for _, fill in fills])


def gaps_to_backtest(store: Store, costs: Costs, state: ShadowState, equity: pd.DataFrame) -> np.ndarray:
    """Paper equity relative to the rule's backtest, per logged day."""
    btc, eth = store.read(ASSETS[0][1]), store.read(ASSETS[1][1])
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    returns = filter_leg(btc, eth, store.read(DATASET), WINDOW, costs).returns
    after = returns[returns.index >= equity["day"].iloc[0]]
    expected = expected_path(after) * state.start_equity
    expected.index = expected.index.normalize()
    return tracking_gaps(equity, expected)


def dollar_report(root: Path, store: Store, costs: Costs) -> str:
    """Equity, trades, the dollar flag and tracking against the backtest."""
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
    last = float(equity["equity"].iloc[-1])
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", len(equity)],
            ["equity (USD)", last],
            ["return since start", last / state.start_equity - 1.0],
            ["trades", len(read_log(path, "trades.jsonl"))],
            ["dollar flag today (1 = long)", float(equity["dollar_flag"].iloc[-1])],
            ["latest dollar value used", str(equity["dollar_latest"].iloc[-1])],
            ["latest gap to backtest", float(gap[-1])],
            ["largest gap to backtest", worst],
        ],
    )
    intro = f"Started {state.start_date} with {state.start_equity:,.0f} USD. Status: **{flag}**."
    return f"# Paper trading: {RULE}\n\n{intro}\n\n{table}"
