"""Every research agent's daily return series (and positions) on common calendar days, pre-2025.

Each agent comes from the builder of the study that introduced it, unchanged, at that study's cost level
(10 bps per side). Duplicates are dropped by name. SOL agents start in 2021 and are left out of this pool.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import NamedTuple

import pandas as pd

from lab.data.store import EVENT_TIME, Store
from lab.research import analog, ensemble, ensemble_three, ensemble_two
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import rules
from lab.research.diversifiers import CASH, RULES, SLEEVES, build_returns, load_prices
from lab.research.ensemble import leg_from_position
from lab.research.ensemble_two import FILTERS
from lab.research.improve import Leg
from lab.research.split import HOLDOUT_START, training

START = pd.Timestamp("2019-06-01", tz="UTC")


def collect(parts: list[dict[str, pd.Series]], end: pd.Timestamp | None = HOLDOUT_START) -> pd.DataFrame:
    """The agents of every part on their common days from START to `end` (None: all), the first copy of a
    name winning."""
    merged: dict[str, pd.Series] = {}
    for part in parts:
        for name, returns in part.items():
            merged.setdefault(name, returns)
    frame = pd.DataFrame(merged).dropna()
    return frame[(frame.index >= START) & (end is None or frame.index < end)]


def etf_prices(store: Store, end: pd.Timestamp | None = HOLDOUT_START) -> dict[str, pd.Series]:
    """The ETF sleeves' total-return prices before `end` (None: all)."""
    tickers = {t for rule in RULES.values() for t, _, _ in rule} | {CASH}
    prices = {t: load_prices(store, t) for t in tickers}
    return {t: p if end is None else p[p.index < end] for t, p in prices.items()}


def first_batch(store: Store, cut: Callable, btc: pd.DataFrame, eth: pd.DataFrame) -> dict:
    """The first study's four agents."""
    nasdaq = cut(store.read(ensemble.MACRO_DATASET))
    supply = cut(store.read(ensemble.STABLE_DATASET))
    return ensemble.build_legs(btc, eth, nasdaq, supply)


class Built(NamedTuple):
    """The study builders' output: the bars and filter series, and every agent with a position as a leg."""

    btc: pd.DataFrame
    eth: pd.DataFrame
    series: dict
    legs: dict[str, Leg]


def build_legs_all(store: Store, cut: Callable) -> Built:
    """Every pool agent that has a daily position, from the builder of the study that introduced it (the first
    copy of a name wins)."""
    btc, eth, xrp, inputs = ensemble_three.load(store, cut)
    series = {dataset: cut(store.read(dataset)) for dataset, _ in FILTERS.values()}
    bars = btc.sort_values(EVENT_TIME).reset_index(drop=True)
    daily, hourly = analog.load(store, cut)
    groups = [
        {"incumbent": leg_from_position(bars, rules(bars["close"])[INCUMBENT], ensemble.COSTS)},
        ensemble_two.build_legs(btc, eth, series),
        first_batch(store, cut, btc, eth),
        ensemble_three.build_legs(btc, eth, xrp, inputs),
        analog.build_legs(daily, hourly),
    ]
    legs: dict[str, Leg] = {}
    for group in groups:
        for name, leg in group.items():
            legs.setdefault(name, leg)
    return Built(btc, eth, series, legs)


def agent_returns(
    store: Store, cut: Callable | None = None, end: pd.Timestamp | None = HOLDOUT_START
) -> pd.DataFrame:
    """All pool agents' daily returns (columns are agent names). `cut` and `end` default to the pre-2025
    data; the one-shot gate holdout passes the identity and None."""
    built = build_legs_all(store, cut or training)
    sleeves = build_returns(built.btc, built.eth, built.series, etf_prices(store, end))
    parts = [{name: leg.returns for name, leg in built.legs.items()}]
    parts.append({name: sleeves[name] for name in SLEEVES})
    return collect(parts, end)


def agent_book(
    store: Store, cut: Callable | None = None, end: pd.Timestamp | None = HOLDOUT_START
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The daily returns and held exposures of the agents that have a position (the ETF sleeves do not), on
    their common days."""
    built = build_legs_all(store, cut or training)
    returns = collect([{name: leg.returns for name, leg in built.legs.items()}], end)
    held = pd.DataFrame({name: leg.held for name, leg in built.legs.items()}).reindex(returns.index)
    return returns, held
