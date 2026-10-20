"""The gate and the equal-vote swarm through the challenge simulator (descriptive, no trials).

Pre-registered in docs/research/preregistration-gate-next.md. The paths are approximate: the agents' costs are
raised from 10 to 30 bps per side by charging the extra on each crypto agent's change in position, and the
crypto exposure is split half BTC and half ETH on the hourly bars and Binance funding of every prop report.
The ETF part has no intraday move. The report reads the days of the gate's holdout, as descriptive reports do.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import pandas as pd

from lab.data.store import Store
from lab.research.allocator import FIRMS_FILE, attempts, load_firms
from lab.research.gate import VARIANTS, load, net_returns, walk_forward
from lab.research.pool import agent_book
from lab.research.prop import (
    BOTH,
    COINS,
    FUNDING,
    HOURLY_BARS,
    Paths,
    basket,
    decision_family,
    hourly_matrix,
    score_rules,
    summarise,
)
from lab.research.report import markdown_table
from lab.research.split_account import TYPICAL
from lab.research.swarm_long import filled_funding
from lab.research.variants import exposure_of

EXTRA_PER_SIDE = 0.0020  # from the studies' 10 bps to the decision level's 30 bps
SIZES = (0.5, 1.0, 1.5, 2.0)
SWARM_MEMBERS = {"incumbent": 0.25, "btc+eth-ensemble": 0.25, "dollar-weak": 0.25}
SLEEVES = ("defensive-trend", "faber-4", "managed-futures")
FIRMS = ("HyroTrader", "Velotrade")


class Strategy(NamedTuple):
    """A strategy's simulator paths and the largest size at which it never needs leverage."""

    name: str
    paths: Paths
    unlevered_limit: float


def swarm_weights(columns: pd.Index, index: pd.Index) -> pd.DataFrame:
    """The equal-vote swarm as weights over the pool: a quarter each to three members and the ETF sleeves."""
    row = dict.fromkeys(columns, 0.0)
    row.update(SWARM_MEMBERS)
    row.update(dict.fromkeys(SLEEVES, 0.25 / len(SLEEVES)))
    return pd.DataFrame([row] * len(index), index=index)


def make_strategy(
    store: Store, name: str, weights: pd.DataFrame, returns: pd.DataFrame, held: pd.DataFrame
) -> Strategy:
    """Simulator paths for agent weights: net returns at 30 bps and the hourly path of the crypto exposure."""
    net = net_returns(weights, returns)
    shared = [c for c in weights.columns if c in held.columns]
    traded = (held.loc[weights.index, shared].diff().abs().fillna(0.0) * weights[shared]).sum(axis=1)
    net = net - EXTRA_PER_SIDE * traded
    exposure = exposure_of(weights, held)
    hourly = {coin: hourly_matrix(store, dataset) for coin, dataset in HOURLY_BARS.items()}
    funding = {coin: filled_funding(store, FUNDING[coin], net.index) for coin in COINS}
    closes, lows, charge = basket(dict.fromkeys(COINS, 0.5 * exposure), net.index, hourly, funding)
    paths = Paths(net.to_numpy(), closes, lows, charge, 0.003)
    return Strategy(name, paths, float(1.0 / max(exposure.max(), 0.05)))


def strategy_rows(strategy: Strategy) -> tuple[list[list[object]], list[list[object]]]:
    """Weak-quartile figures over the sub-family and the typical shape, at each size up to the limit."""
    weak, typical = [], []
    for size in SIZES:
        used = min(size, strategy.unlevered_limit)
        scaled = strategy.paths.scaled(used)
        scores = [s for s in (score_rules(scaled, r, BOTH) for r in decision_family()) if s]
        s = summarise(strategy.name, used, scores)
        weak.append(
            [strategy.name, size, used, s.weak_pass, s.weak_stuck, s.median_days, s.weak_survive, s.income]
        )
        one = score_rules(scaled, TYPICAL, BOTH)
        if one is not None:
            typical.append(
                [strategy.name, size, used, one.p_pass, one.stuck, one.median_days, one.p_survive, one.income]
            )
    return weak, typical


def firm_rows(strategy: Strategy, firms: list) -> list[list[object]]:
    """The allocator's value per attempt for the eligible firms at $50k, at each size."""
    rows = []
    for size in SIZES:
        scaled = strategy.paths.scaled(min(size, strategy.unlevered_limit))
        for firm in firms:
            attempt = next(a for a in attempts(firm, scaled) if a.size == 50_000)
            rows.append(
                [
                    strategy.name,
                    size,
                    firm.name,
                    attempt.p_pass,
                    attempt.p_survive,
                    attempt.income_net,
                    attempt.value,
                ]
            )
    return rows


HEADERS = [
    "strategy",
    "size",
    "size used",
    "P(pass within a year)",
    "stuck",
    "median days",
    "P(survive 1y)",
    "payouts",
]


def gate_prop_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered descriptive comparison."""
    returns, features = load(store, holdout=True)
    held = agent_book(store, cut=lambda frame: frame, end=None)[1].reindex(returns.index)
    gate_weights = walk_forward(VARIANTS[0], returns, features).weights
    strategies = [
        make_strategy(store, "gate-trailing", gate_weights, returns, held),
        make_strategy(store, "swarm-4", swarm_weights(returns.columns, gate_weights.index), returns, held),
    ]
    firms = [f for f in load_firms(FIRMS_FILE) if f.name in FIRMS]
    weak, typical, values = [], [], []
    for strategy in strategies:
        w, t = strategy_rows(strategy)
        weak += w
        typical += t
        values += firm_rows(strategy, firms)
    days = len(gate_weights)
    return "\n\n".join(
        [
            "# The gate through the challenge simulator",
            "Generated by `lab research gate-prop`. Descriptive, no trials; pre-registered in "
            "`docs/research/preregistration-gate-next.md`. "
            f"{days} days from {gate_weights.index.min():%Y-%m-%d} to {gate_weights.index.max():%Y-%m-%d} "
            "(the gate's holdout days included). Approximate paths: costs raised to 30 bps per side on the "
            "crypto agents' changes, exposure split half BTC and half ETH on hourly bars with Binance "
            "funding, "
            "no intraday move for the ETF part. P2 sizer and daily guard (hourly fill). Sizes above the "
            "largest unlevered size are capped there: "
            + ", ".join(f"{s.name} {s.unlevered_limit:.2f}" for s in strategies)
            + ".",
            "## Weak quartile across the owner's 32-cell sub-family",
            markdown_table(HEADERS, weak),
            "## One typical shape: one phase, 10% target, 5% daily cap, 10% static floor",
            markdown_table(HEADERS, typical),
            "## Value per attempt at $50k (the allocator's corrected formula)",
            markdown_table(
                [
                    "strategy",
                    "size",
                    "firm",
                    "P(pass within a year)",
                    "P(survive 1y)",
                    "net yearly income",
                    "value",
                ],
                values,
            ),
            "Value per attempt ignores firm execution and risk. The paths are approximate and include the "
            "days the gate was confirmed on.",
        ]
    )
