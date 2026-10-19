"""P6: cap-aware sizing, per-coin caps, signal simplification and weekly decisions (trials 58 to 61).

Pre-registered in docs/research/preregistration-p6-sizing.md before any item was run. Everything is built
from per-coin legs (position, returns, hourly lows and closes, funding) so that each coin can be sized on its
own largest recent one-day loss, and scored by the corrected challenge simulator on the owner's decision
sub-family with the guard as a backstop, the hourly-fill bound deciding.
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import rules
from lab.research.ensemble import known_indicator
from lab.research.ensemble_two import FILTERS, below_average
from lab.research.hypothetical import CRYPTO
from lab.research.moments import base_sigma, exposure
from lab.research.portfolio import ensemble_rule
from lab.research.prop import (
    BOTH,
    COINS,
    DECISION_COSTS,
    FUNDING,
    HOURLY_BARS,
    PICKED,
    START,
    Layers,
    Paths,
    Summary,
    daily_funding,
    decision_family,
    hourly_matrix,
    load_inputs,
    row_min,
    score_rules,
    strategy_paths,
    summarise,
)
from lab.research.report import markdown_table

TRAIL, MIN_HISTORY, K = 250, 60, 0.8
COSTS = Costs(20.0, 10.0)  # 30 bps per side, the decision level
GUARD = Layers(guard=True)
STOP = Layers(guard=True, stop=True)
ITEMS = ("1 cap-aware (basket)", "2 cap-aware (per coin)", "3 shadow alone (per coin)", "4 weekly (per coin)")
MAX_PASS_LOSS = 0.05


def positions(name: str, coin: str, bars: pd.DataFrame, series: dict) -> pd.Series:
    """A strategy's daily target position in one coin, as a fraction of the account (the rules' own)."""
    close = bars["close"]
    if name == "incumbent":
        return rules(close)[INCUMBENT] if coin == "BTC-USD" else pd.Series(0.0, index=bars.index)
    if name == "shadow":
        return 0.5 * ensemble_rule(close)
    dataset, window = FILTERS["dollar-weak"]
    ordered = series[dataset].sort_values(EVENT_TIME)
    flag = known_indicator(
        pd.DatetimeIndex(bars[EVENT_TIME]), ordered, below_average(series[dataset], window)
    )
    return 0.5 * pd.Series(flag.to_numpy(), index=bars.index) * exposure(base_sigma(close))


def trio_positions(coin: str, bars: pd.DataFrame, series: dict) -> pd.Series:
    """The crypto trio's position in one coin: equal thirds of its three rules."""
    return sum(positions(n, coin, bars, series) for n in ("incumbent", "shadow", "dollar-weak")) / 3


def weekly(position: pd.Series, bars: pd.DataFrame) -> pd.Series:
    """The position decided on the first day of each week and held through it."""
    first = pd.Series((pd.to_datetime(bars[EVENT_TIME]).dt.weekday == 0).to_numpy(), index=position.index)
    return position.where(first | (position.index == position.index[0])).ffill().fillna(0.0)


class Leg(NamedTuple):
    """One coin's contribution: its Paths on the common calendar."""

    coin: str
    paths: Paths


def leg_paths(
    position: pd.Series, bars: pd.DataFrame, hourly: tuple, funding: pd.Series, index: pd.Index
) -> Paths:
    """Backtest a position on one coin and attach the coin's hourly path and funding at the held weight."""
    result = backtest(bars, position.fillna(0.0), COSTS)
    held = position.shift(1).fillna(0.0)
    held.index = result.returns.index
    held, returns = held.reindex(index).fillna(0.0), result.returns.reindex(index).fillna(0.0)
    w = held.to_numpy()
    closes, lows = (m.reindex(index).to_numpy() for m in hourly)
    any_data = ~np.isnan(closes).all(axis=1)
    closes, lows = w[:, None] * np.nan_to_num(closes), w[:, None] * np.nan_to_num(lows)
    closes[~any_data], lows[~any_data] = np.nan, np.nan
    fund = w * funding.reindex(index).fillna(0.0).to_numpy()
    return Paths(returns.to_numpy(), closes, lows, fund, COSTS.per_side)


def combine(legs: list[Paths]) -> Paths:
    """The account: the legs' returns, paths and funding added (each leg is already a share of capital)."""
    daily = sum(leg.daily for leg in legs)
    closes = np.nansum([leg.closes for leg in legs], axis=0)
    lows = np.nansum([leg.lows for leg in legs], axis=0)
    missing = np.all([np.isnan(leg.closes).all(axis=1) for leg in legs], axis=0)
    closes[missing], lows[missing] = np.nan, np.nan
    return Paths(daily, closes, lows, sum(leg.funding for leg in legs), legs[0].per_side)


def trailing_worst(paths: Paths) -> np.ndarray:
    """The largest one-day loss (on the lows, the close where there are none) over the trailing 250 days,
    known at the start of each day; NaN until 60 days of history."""
    worst = row_min(paths.lows)
    loss = -np.where(np.isnan(worst), paths.daily, np.minimum(worst, paths.daily))
    return pd.Series(loss).rolling(TRAIL, min_periods=MIN_HISTORY).max().shift(1).to_numpy()


def cap_aware(paths: Paths, cap: float) -> Paths:
    """Item 1: the position times min(1, 0.8 x cap / largest recent one-day loss); zero without history."""
    worst = trailing_worst(paths)
    with np.errstate(divide="ignore", invalid="ignore"):
        scale = np.where(np.isnan(worst) | (worst <= 0), 0.0, np.minimum(1.0, K * cap / worst))
    return Paths(
        paths.daily * scale,
        paths.closes * scale[:, None],
        paths.lows * scale[:, None],
        paths.funding * scale,
        paths.per_side,
    )


class Inputs(NamedTuple):
    """Everything the items need: bars, the filter series, the coins' hourly matrices and funding, and the
    calendar."""

    bars: dict[str, pd.DataFrame]
    series: dict
    hourly: dict[str, tuple]
    funding: dict[str, pd.Series]
    index: pd.Index


def inputs_for(store: Store) -> tuple[Inputs, Paths]:
    """The inputs, and the baseline (the trio at 0.75x with both P2 layers' paths, from the simulator)."""
    btc, eth, series, prices = load_inputs(store)
    base = strategy_paths(store, (btc, eth, series, prices), COSTS)[CRYPTO].scaled(PICKED[CRYPTO])
    bars = {
        c: f.sort_values(EVENT_TIME).reset_index(drop=True) for c, f in (("BTC-USD", btc), ("ETH-USD", eth))
    }
    index = pd.DatetimeIndex(bars["BTC-USD"][EVENT_TIME])
    index = index[index >= START]
    hourly = {c: hourly_matrix(store, d) for c, d in HOURLY_BARS.items()}
    funding = {c: daily_funding(store, d) for c, d in FUNDING.items()}
    return Inputs(bars, series, hourly, funding, index), base


def legs_for(inputs: Inputs, strategy: str, by_week: bool = False) -> list[Paths]:
    """Per-coin legs of the trio or of the shadow candidate, daily or weekly positions."""
    legs = []
    for coin in COINS:
        bars = inputs.bars[coin]
        position = (
            trio_positions(coin, bars, inputs.series)
            if strategy == CRYPTO
            else positions("shadow", coin, bars, inputs.series)
        )
        if by_week:
            position = weekly(position, bars)
        legs.append(leg_paths(position, bars, inputs.hourly[coin], inputs.funding[coin], inputs.index))
    return legs


def item_paths(inputs: Inputs, item: str, cap: float) -> Paths:
    """The account paths for one pre-registered item at one cap."""
    if item == ITEMS[0]:
        return cap_aware(combine(legs_for(inputs, CRYPTO)), cap)
    if item == ITEMS[1]:
        return combine([cap_aware(leg, cap) for leg in legs_for(inputs, CRYPTO)])
    if item == ITEMS[2]:
        return combine([cap_aware(leg, cap) for leg in legs_for(inputs, "shadow")])
    return combine([cap_aware(leg, cap) for leg in legs_for(inputs, CRYPTO, by_week=True)])


def score_item(inputs: Inputs, item: str, layers: Layers) -> Summary:
    """One item across the decision sub-family (each cell sized to its own cap)."""
    by_cap = {cap: item_paths(inputs, item, cap) for cap in {r.cap for r in decision_family()}}
    scores = [s for s in (score_rules(by_cap[r.cap], r, layers) for r in decision_family()) if s]
    return summarise(item, 1.0, scores)


class Verdict(NamedTuple):
    """One item against its reference under the pre-registered rule."""

    item: str
    reference: str
    survival_up: bool
    pass_kept: bool

    @property
    def adopted(self) -> bool:
        """Both conditions on the hourly-fill bound."""
        return self.survival_up and self.pass_kept


def judge(item: str, candidate: Summary, reference: Summary, reference_name: str) -> Verdict:
    """Adopted only if pessimistic survival rises and pessimistic pass falls by at most 0.05."""
    up = not math.isnan(candidate.weak_survive) and (
        math.isnan(reference.weak_survive) or candidate.weak_survive > reference.weak_survive
    )
    kept = not math.isnan(candidate.weak_pass) and candidate.weak_pass >= reference.weak_pass - MAX_PASS_LOSS
    return Verdict(item, reference_name, up, kept)


def p6_report(store: Store, _args: argparse.Namespace) -> str:
    """The four items against the corrected baseline on the decision sub-family."""
    inputs, base_paths = inputs_for(store)
    sub = decision_family()
    baseline = summarise(
        "baseline: trio 0.75x, both P2 layers",
        0.75,
        [s for s in (score_rules(base_paths, r, BOTH) for r in sub) if s],
    )
    realistic = {item: score_item(inputs, item, GUARD) for item in ITEMS}
    optimistic = {item: score_item(inputs, item, STOP) for item in ITEMS}
    verdicts = [
        judge(ITEMS[0], realistic[ITEMS[0]], baseline, "baseline"),
        judge(ITEMS[1], realistic[ITEMS[1]], baseline, "baseline"),
        judge(ITEMS[2], realistic[ITEMS[2]], realistic[ITEMS[1]], ITEMS[1]),
        judge(ITEMS[3], realistic[ITEMS[3]], realistic[ITEMS[1]], ITEMS[1]),
    ]
    rows = [
        [
            baseline.strategy,
            baseline.weak_pass,
            baseline.weak_stuck,
            baseline.median_days,
            baseline.weak_survive,
            baseline.income,
            math.nan,
        ]
    ]
    rows += [
        [
            i,
            realistic[i].weak_pass,
            realistic[i].weak_stuck,
            realistic[i].median_days,
            realistic[i].weak_survive,
            realistic[i].income,
            optimistic[i].weak_pass,
        ]
        for i in ITEMS
    ]
    adopted = [v.item for v in verdicts if v.adopted]
    return "\n\n".join(
        [
            "# P6: cap-aware sizing, per-coin caps, simplification and weekly decisions",
            "Generated by `lab research p6`. Pre-registered in `docs/research/preregistration-p6-sizing.md` "
            f"before any item was run (trials 58 to 61). Decision sub-family ({len(sub)} cells), "
            f"{DECISION_COSTS} "
            "per side, Binance funding charged, the P2 guard as a backstop with its hourly fill deciding and "
            "the ideal-stop pass rate shown for information. Each cell sizes the position to its own cap.",
            ("**Adopted: " + ", ".join(f"`{a}`" for a in adopted) + ".**")
            if adopted
            else "**No item is adopted.**",
            markdown_table(
                [
                    "item",
                    "P(pass within a year), weak quartile",
                    "stuck share, worse quartile",
                    "median days",
                    "P(survive 1y), weak quartile",
                    "funded income",
                    "P(pass), ideal stop",
                ],
                rows,
            ),
            "## The pre-registered rule",
            markdown_table(
                ["item", "reference", "survival rises", "pass kept (at most 0.05 lower)", "adopted"],
                [[*v, v.adopted] for v in verdicts],
            ),
        ]
    )
