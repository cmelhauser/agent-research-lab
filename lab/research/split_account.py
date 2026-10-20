"""A fixed coin split (BTC 60%, ETH 20%, XRP 10%, SOL 10%) through the challenge simulator.

Descriptive, no trials: the owner asked what a $50k account split $30k/$10k/$5k/$5k would have done in the
prop-firm rule family. Two ways of running the split are shown, the trend rules on each coin and buy and
hold, each with no layers, the daily guard, and both execution layers, at three sizes. **Only data before
2025-01-01 is read** (the XRP and SOL holdout is still unspent), from 2021-01-01 because SOL starts in
2020-08. The funded year needs a full year after each pass, so late starts drop out of the survival and
income figures; a four-year window gives few independent starts, and the numbers are indicative only.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import pandas as pd

from lab.data.store import EVENT_TIME, Store
from lab.research.altcoins import COIN_DATASETS, START
from lab.research.altcoins import FUNDING_DATASETS as FUNDING
from lab.research.p6 import combine, leg_paths
from lab.research.portfolio import ensemble_rule
from lab.research.prop import (
    BOTH,
    NONE,
    Layers,
    Paths,
    RuleSet,
    Summary,
    check_paths,
    daily_funding,
    decision_family,
    hourly_matrix,
    score_rules,
    summarise,
)
from lab.research.report import markdown_table
from lab.research.split import HOLDOUT_START

WEIGHTS = {"BTC-USD": 0.6, "ETH-USD": 0.2, "XRP-USD": 0.1, "SOL-USD": 0.1}
ACCOUNT = 50_000.0
HOURLY = {
    "BTC-USD": "coinbase/candles/BTC-USD/3600",
    "ETH-USD": "binance/spot/klines/ETHUSDT/1h",
    "XRP-USD": "binance/spot/klines/XRPUSDT/1h",
    "SOL-USD": "binance/spot/klines/SOLUSDT/1h",
}
STRATEGIES = ("trend rules", "buy and hold")
LAYERS = (NONE, Layers(guard=True), BOTH)
SIZES = (1.0, 0.5, 0.35)
TYPICAL = RuleSet((0.10,), 0.05, 0.10, False, (0, 0.0), None, None)  # one phase, 5% cap, 10% static floor


class Inputs(NamedTuple):
    """Pre-2025 daily bars, hourly matrices and funding per coin, and the study's calendar."""

    bars: dict[str, pd.DataFrame]
    hourly: dict[str, tuple]
    funding: dict[str, pd.Series]
    index: pd.DatetimeIndex


def load(store: Store) -> Inputs:
    """Bars cut at the holdout; hourly and funding series are only ever indexed by the pre-2025 calendar."""
    bars = {}
    for coin, dataset in COIN_DATASETS.items():
        frame = store.read(dataset)
        frame = frame[frame["available_at"] < HOLDOUT_START].sort_values(EVENT_TIME).reset_index(drop=True)
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
        bars[coin] = frame
    index = pd.DatetimeIndex(bars["BTC-USD"][EVENT_TIME])
    index = index[(index >= START) & (index < HOLDOUT_START)]
    hourly = {coin: hourly_matrix(store, dataset) for coin, dataset in HOURLY.items()}
    funding = {coin: daily_funding(store, dataset) for coin, dataset in FUNDING.items()}
    return Inputs(bars, hourly, funding, index)


def position(strategy: str, coin: str, bars: pd.DataFrame) -> pd.Series:
    """The coin's target position as a fraction of the account: its weight times the rule (or 1 to hold)."""
    rule = ensemble_rule(bars["close"]) if strategy == STRATEGIES[0] else 1.0
    return WEIGHTS[coin] * pd.Series(rule, index=bars.index)


def account_paths(inputs: Inputs, strategy: str) -> Paths:
    """The whole account's paths: each coin's leg (daily returns, hourly lows and closes, funding) added."""
    legs = [
        leg_paths(
            position(strategy, coin, inputs.bars[coin]),
            inputs.bars[coin],
            inputs.hourly[coin],
            inputs.funding[coin],
            inputs.index,
        )
        for coin in WEIGHTS
    ]
    paths = combine(legs)
    check_paths(paths, strategy)
    return paths


def rows_for(strategy: str, paths: Paths) -> list[list[object]]:
    """Weak-quartile figures across the decision sub-family for every layer set and size."""
    rows = []
    for layers in LAYERS:
        for size in SIZES:
            scores = [s for s in (score_rules(paths.scaled(size), r, layers) for r in decision_family()) if s]
            summary: Summary = summarise(strategy, size, scores)
            rows.append(
                [
                    strategy,
                    layers.label,
                    size,
                    summary.weak_pass,
                    summary.weak_stuck,
                    summary.median_days,
                    summary.weak_survive,
                    round(summary.income * ACCOUNT),
                ]
            )
    return rows


def typical_rows(strategy: str, paths: Paths) -> list[list[object]]:
    """The same figures in one typical rule shape (one phase, 5% daily cap, 10% static floor)."""
    rows = []
    for layers in LAYERS:
        for size in SIZES:
            score = score_rules(paths.scaled(size), TYPICAL, layers)
            if score is not None:
                rows.append(
                    [
                        strategy,
                        layers.label,
                        size,
                        score.p_pass,
                        score.stuck,
                        score.median_days,
                        score.p_survive,
                        round(score.income * ACCOUNT),
                    ]
                )
    return rows


HEADERS = [
    "strategy",
    "layers",
    "size",
    "P(pass within a year)",
    "stuck",
    "median days to pass",
    "P(survive funded year)",
    "median payouts in a funded year ($)",
]


def split_account_report(store: Store, _args: argparse.Namespace) -> str:
    """The split through the simulator, pre-2025 only."""
    inputs = load(store)
    paths = {strategy: account_paths(inputs, strategy) for strategy in STRATEGIES}
    weights = ", ".join(f"{c.split('-', maxsplit=1)[0]} {w:.0%}" for c, w in WEIGHTS.items())
    return "\n\n".join(
        [
            "# A fixed coin split through the challenge simulator",
            "Generated by `lab research split-account`. Descriptive, no trials. "
            f"Split: {weights} of a ${ACCOUNT:,.0f} account at size 1.0; sizes below 1 scale every position. "
            f"{len(inputs.index)} days from {inputs.index.min():%Y-%m-%d} to {inputs.index.max():%Y-%m-%d}; "
            "data from 2025-01-01 is not read (the XRP and SOL holdout is unspent). 30 bps per side, "
            "Binance funding charged per coin, the guard's hourly fill (the realistic bound). The funded "
            "year needs a full year after the pass, so late starts drop out of survival and payouts; a "
            "four-year window gives few independent starts and the figures are indicative only.",
            "## Weak quartile across the owner's 32-cell sub-family (no time limit, static floor)",
            markdown_table(HEADERS, [r for s in STRATEGIES for r in rows_for(s, paths[s])]),
            "## One typical shape: one phase, 10% target, 5% daily cap, 10% static floor",
            markdown_table(HEADERS, [r for s in STRATEGIES for r in typical_rows(s, paths[s])]),
        ]
    )
