"""Swarm variants not tried before: dedup, vol-target, thread parity, consensus scaling, bagged shadow.

Pre-registered in docs/research/preregistration-gate-next.md (trials 81 and 82) and
docs/research/preregistration-swarm-ideas.md (trials 83 to 85) before any result was computed. Judged on
2021-2024 only; the 2025+ data is spent for this pool, so a variant can be confirmed only forward. The
idle-cash table is descriptive and reads the later days as every descriptive report does.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR, cagr, sma_trend, vol_target
from lab.research.ensemble import COSTS
from lab.research.gate import (
    ALL,
    COST,
    EVAL_START,
    REFIT,
    SWARM,
    baselines,
    cluster_frame,
    cluster_labels,
    load,
    net_returns,
    stats_row,
    walk_forward,
)
from lab.research.gate import (
    VARIANTS as GATES,
)
from lab.research.improve import average, run_leg
from lab.research.moments import annual_vol, judge_all
from lab.research.pool import agent_book
from lab.research.portfolio import CANDIDATE, ETH_DAILY, yearly_rows
from lab.research.report import markdown_table
from lab.research.split import HOLDOUT_START, training
from lab.research.threads import VOTE_MIN

GATE = GATES[0]
DEDUP, VOLTARGET, PARITY, CONSENSUS, BAGGED = (
    "gate-dedup",
    "gate-voltarget",
    "thread-parity",
    "consensus-scaled",
    "shadow-bagged",
)
POOL_VARIANTS = (DEDUP, VOLTARGET, PARITY, CONSENSUS)
N_TRIALS = 85
TARGET_VOL, MAX_SCALE, VOL_DAYS = 0.15, 3.0, 20
PARITY_DAYS, CONSENSUS_DAYS, CONSENSUS_CLIP = 60, 250, (0.25, 1.5)
BAG_WINDOWS = (40, 60, 80, 100, 120, 150, 180, 200, 250)
CRYPTO_VOTES = "crypto-votes"
DRAWDOWN_SLACK, MAX_VOL_RATIO, MIN_P = 1.25, 0.90, 0.40
CASH = "BIL"


def dedupe(returns: pd.DataFrame) -> pd.DataFrame:
    """The pool without any agent whose daily returns equal an earlier agent's."""
    keep: list[str] = []
    for name in returns.columns:
        if not any(np.allclose(returns[name], returns[other], atol=1e-12) for other in keep):
            keep.append(name)
    return returns[keep]


def exposure_of(weights: pd.DataFrame, held: pd.DataFrame) -> pd.Series:
    """The gate's total crypto exposure: weight times position, summed over the agents that have one."""
    shared = [c for c in weights.columns if c in held.columns]
    return (weights[shared] * held.loc[weights.index, shared]).sum(axis=1)


def vol_targeted(base: pd.Series, exposure: pd.Series) -> pd.Series:
    """`base` scaled toward 15% volatility from its own previous 20 days, unlevered, scale changes costed."""
    sigma = base.rolling(VOL_DAYS).std().shift(1) * np.sqrt(PER_YEAR)
    scale = (TARGET_VOL / sigma).clip(upper=MAX_SCALE).fillna(1.0)
    scale = np.minimum(scale, 1.0 / exposure.clip(lower=0.05))
    return scale * base - COST * scale.diff().abs().fillna(0.0) * exposure


def thread_parity(returns: pd.DataFrame, begin: pd.Timestamp | None = None) -> pd.DataFrame:
    """Daily agent weights from `begin` (default: the evaluation start): threads (refit every REFIT days)
    weighted by inverse trailing volatility."""
    days = np.flatnonzero(returns.index >= (EVAL_START if begin is None else begin))
    frames = []
    for start in days[::REFIT]:
        labels = cluster_labels(returns.iloc[:start])
        threads = cluster_frame(returns, labels)
        vol = threads.rolling(PARITY_DAYS).std().shift(1).clip(lower=1e-4)
        inverse = (1.0 / vol).loc[returns.index[start : start + REFIT]]
        weights = inverse.div(inverse.sum(axis=1), axis=0).fillna(1.0 / threads.shape[1])
        size = pd.Series(labels).value_counts()
        frames.append(
            pd.DataFrame({a: weights[labels[i]] / size[labels[i]] for i, a in enumerate(returns.columns)})
        )
    return pd.concat(frames)


def consensus_scaled(returns: pd.DataFrame, held: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """The equal mix of the agents with a position, and the mix scaled by the share long over its mean."""
    voters = held.columns
    null = returns[voters].mean(axis=1)
    share = (held > VOTE_MIN).mean(axis=1)
    mean = share.rolling(CONSENSUS_DAYS, min_periods=60).mean().shift(1)
    exposure = held.mean(axis=1)
    scale = (share / mean).clip(*CONSENSUS_CLIP).fillna(1.0)
    scale = np.minimum(scale, 1.0 / exposure.clip(lower=0.05))
    return null, scale * null - COST * scale.diff().abs().fillna(0.0) * exposure


def bagged_rule(close: pd.Series) -> pd.Series:
    """The mean of nine SMA trend indicators times the 40% volatility target."""
    return pd.concat([sma_trend(close, w) for w in BAG_WINDOWS], axis=1).mean(axis=1) * vol_target(close)


def bagged_shadow(store: Store) -> pd.Series:
    """The bagged rule on BTC and ETH, half each, at the studies' 10 bps per side."""
    legs = []
    for dataset in (DAILY, ETH_DAILY):
        frame = training(store.read(dataset))
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
        legs.append(run_leg(frame, bagged_rule, COSTS))
    return average(legs[0], legs[1]).returns


class Forward(NamedTuple):
    """Whether a variant earns a forward test, and why."""

    name: str
    qualifies: bool
    reason: str


def forward_decision(name: str, frame: pd.DataFrame, judged_swarm) -> Forward:
    """The pre-registered rule for one variant: against `gate-trailing` for the gate follow-ups, against
    `all-agents` or as a risk reducer against `swarm-4` for the new ideas."""
    sharpe, drawdown = annualized_sharpe(frame[name], PER_YEAR), max_drawdown(frame[name])
    if name in (DEDUP, VOLTARGET):
        ok = (
            sharpe >= annualized_sharpe(frame[GATE], PER_YEAR)
            and drawdown <= DRAWDOWN_SLACK * max_drawdown(frame[GATE])
            and judged_swarm.vol_ratio <= MAX_VOL_RATIO
        )
        return Forward(
            name,
            bool(ok),
            "Sharpe not below the gate's, drawdown within 1.25x, volatility at most 0.9x the swarm's",
        )
    better = sharpe >= annualized_sharpe(frame[ALL], PER_YEAR) and drawdown <= max_drawdown(frame[ALL])
    reducer = (
        judged_swarm.vol_ratio <= MAX_VOL_RATIO
        and judged_swarm.verdict.drawdown_ok
        and judged_swarm.verdict.p_better >= MIN_P
    )
    return Forward(
        name,
        bool(better or reducer),
        "beats all-agents on Sharpe and drawdown, or a risk reducer against the swarm",
    )


def idle_cash_rows(
    store: Store, weights: pd.DataFrame, held: pd.DataFrame, net: pd.Series
) -> list[list[object]]:
    """The gate's figures with the unused crypto capital earning the T-bill ETF, before and after 2025."""
    prices = store.read(f"yahoo/daily/{CASH}").sort_values(EVENT_TIME)
    cash = pd.Series(
        prices["adjclose"].astype(float).to_numpy(),
        index=pd.DatetimeIndex(pd.to_datetime(prices[EVENT_TIME], utc=True)),
    )
    daily = cash.pct_change().reindex(net.index).fillna(0.0)
    idle = (1.0 - exposure_of(weights, held)).clip(lower=0.0)
    boosted = net + idle * daily
    rows = []
    for label, mask in (("2021-2024", net.index < HOLDOUT_START), ("2025 on", net.index >= HOLDOUT_START)):
        for name, series in (("gate-trailing", net), ("gate-trailing + idle cash", boosted)):
            part = series[mask]
            rows.append(
                [
                    label,
                    name,
                    annualized_sharpe(part, PER_YEAR),
                    annual_vol(part),
                    max_drawdown(part),
                    cagr(part),
                ]
            )
    return rows


def evaluation_frame(store: Store) -> pd.DataFrame:
    """The baselines and every variant's net returns on the 2021-2024 evaluation days."""
    returns, features = load(store)
    book_returns, held = agent_book(store)
    held = held.reindex(returns.index)
    gate_walk = walk_forward(GATE, returns, features)
    gate_net = net_returns(gate_walk.weights, returns)
    deduped = dedupe(returns)
    null, scaled = consensus_scaled(book_returns.reindex(returns.index), held)
    variants = {
        GATE: gate_net,
        DEDUP: net_returns(walk_forward(GATE, deduped, features).weights, deduped),
        VOLTARGET: vol_targeted(gate_net, exposure_of(gate_walk.weights, held)),
        PARITY: net_returns(thread_parity(returns), returns),
        CRYPTO_VOTES: null,
        CONSENSUS: scaled,
        BAGGED: bagged_shadow(store),
    }
    return pd.concat([baselines(returns), pd.DataFrame(variants)], axis=1).dropna()


def cash_table(store: Store) -> list[list[object]]:
    """The idle-cash rows on all stored days (descriptive)."""
    returns, features = load(store, holdout=True)
    held = agent_book(store, cut=lambda f: f, end=None)[1].reindex(returns.index)
    walk = walk_forward(GATE, returns, features)
    return idle_cash_rows(store, walk.weights, held, net_returns(walk.weights, returns))


def variants_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered comparisons."""
    frame = evaluation_frame(store)
    judged_swarm = {
        j.verdict.name: j
        for j in judge_all(frame[[SWARM, *POOL_VARIANTS]], POOL_VARIANTS, N_TRIALS, base=SWARM)
    }
    decisions = [forward_decision(v, frame, judged_swarm[v]) for v in POOL_VARIANTS]
    bag = judge_all(frame[[CANDIDATE, BAGGED]], (BAGGED,), N_TRIALS, base=CANDIDATE)[0]
    cash_rows = cash_table(store)
    return "\n\n".join(
        [
            "# Swarm variants not tried before",
            "Generated by `lab research variants`. Pre-registered in "
            "`docs/research/preregistration-gate-next.md` and "
            "`docs/research/preregistration-swarm-ideas.md` before any result was computed (trials 81 to "
            f"85, Deflated Sharpe at {N_TRIALS}). {len(frame)} evaluation days from "
            f"{frame.index.min():%Y-%m-%d} to "
            f"{frame.index.max():%Y-%m-%d}; the 2025+ data is spent for this pool, so a variant can only be "
            "confirmed forward.",
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [stats_row(c, frame[c]) for c in frame],
            ),
            "## Against the equal-vote swarm",
            markdown_table(
                ["variant", "P(Sharpe higher)", "drawdown no larger", "DSR", "vol ratio"],
                [
                    [
                        v,
                        judged_swarm[v].verdict.p_better,
                        judged_swarm[v].verdict.drawdown_ok,
                        judged_swarm[v].verdict.dsr,
                        judged_swarm[v].vol_ratio,
                    ]
                    for v in POOL_VARIANTS
                ],
            ),
            "## Earns a forward test (the pre-registered rules)",
            markdown_table(
                ["variant", "forward test", "rule"], [[d.name, d.qualifies, d.reason] for d in decisions]
            ),
            "## The bagged shadow against the shadow candidate (replacement rule, DSR at 85 trials)",
            markdown_table(
                ["P(Sharpe higher)", "drawdown no larger", "DSR", "replaces"],
                [[bag.verdict.p_better, bag.verdict.drawdown_ok, bag.verdict.dsr, bag.verdict.qualifies]],
            ),
            "## Descriptive: idle-cash yield (real accounts only; unused capital earns the T-bill ETF)",
            markdown_table(["period", "strategy", "Sharpe", "annual vol", "max DD", "CAGR"], cash_rows),
            "## Sharpe by calendar year",
            markdown_table(["year", *frame.columns], yearly_rows(frame)),
        ]
    )
