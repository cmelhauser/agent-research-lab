"""The forward test of swarm-complement: the frozen strategy on the days after the pool's holdout.

Pre-registered in docs/research/preregistration-complement-forward.md. Reruns the agent's strategy on all
stored 4-hour bars and applies the harness's measurements to the days from 2026-10-01 only. It says "too few
days" below 60 days, is a progress note until 120 days, and then applies the four fixed conditions.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.acceptance import audit_source, load_strategy
from lab.backtest.complement import (
    CORR_FREE,
    DOWNTREND,
    NAME,
    daily_returns,
    mean_change,
    placebo_floor,
)
from lab.backtest.complement import (
    MIN_DAYS as MIN_DOWN_DAYS,
)
from lab.backtest.metrics import annualized_sharpe
from lab.data.store import Store
from lab.research import timeframe
from lab.research.classical import PER_YEAR
from lab.research.gate import VARIANTS, load, net_returns, walk_forward
from lab.research.report import markdown_table
from lab.research.threads import contexts_from

AGENT_DIR = Path(__file__).resolve().parents[2] / "agents" / "swarm-complement"
FORWARD_START = pd.Timestamp("2026-10-01", tz="UTC")
MIN_FORWARD, DECIDE_FORWARD = 60, 120


class Forward(NamedTuple):
    """The forward measurements."""

    days: int
    delta_sharpe: float
    placebo_floor: float
    own_sharpe: float
    max_corr: float
    down_days: int
    down_sharpe: float


def measure(returns: pd.DataFrame, features: pd.DataFrame, mine: pd.Series) -> Forward | None:
    """The measurements on the days from FORWARD_START, or None when there are none."""
    if returns.index.max() < FORWARD_START:
        return None
    net = net_returns(walk_forward(VARIANTS[0], returns, features, FORWARD_START).weights, returns)
    days = net.index[net.index >= FORWARD_START]
    bases = [net[days], returns.mean(axis=1).reindex(days)]
    own = mine.reindex(days).fillna(0.0)
    delta, _ = mean_change(bases, own)
    window = returns.reindex(days)
    corr = float(window.corrwith(own).abs().max())
    context = contexts_from(features)
    down = context.index[context.isin(DOWNTREND) & (context.index >= FORWARD_START)]
    down_sharpe = (
        annualized_sharpe(mine.reindex(down).fillna(0.0), PER_YEAR) if len(down) >= MIN_DOWN_DAYS else 0.0
    )
    return Forward(
        len(days),
        delta,
        placebo_floor(bases, float(own.std())),
        annualized_sharpe(own, PER_YEAR),
        corr,
        len(down),
        down_sharpe,
    )


def forward_text(result: Forward | None, last_day: pd.Timestamp) -> str:
    """The report: a waiting note, a progress table, or the table and the fixed conditions."""
    head = "# swarm-complement going forward"
    if result is None or result.days < MIN_FORWARD:
        days = 0 if result is None else result.days
        return (
            f"{head}\n\nToo few days: {days} forward days since {FORWARD_START:%Y-%m-%d} (every pool agent "
            f"has data to {last_day:%Y-%m-%d}; the minimum is {MIN_FORWARD}). Rerun after the next "
            "month's archive is fetched."
        )
    tested = result.down_days >= MIN_DOWN_DAYS
    down_holds: bool | str = result.down_sharpe >= 0.0 if tested else "untested"
    checks = [
        [
            "change in Sharpe at least the placebo floor",
            result.delta_sharpe,
            result.placebo_floor,
            result.delta_sharpe >= result.placebo_floor,
        ],
        ["own Sharpe at least 0", result.own_sharpe, 0.0, result.own_sharpe >= 0.0],
        [
            f"largest correlation at most {CORR_FREE}",
            result.max_corr,
            CORR_FREE,
            result.max_corr <= CORR_FREE,
        ],
        [f"downtrend Sharpe at least 0 ({result.down_days} days)", result.down_sharpe, 0.0, down_holds],
    ]
    ready = result.days >= DECIDE_FORWARD
    passed = all(c[3] is True for c in checks)
    if not ready:
        verdict = (
            f"{result.days} forward days is below the {DECIDE_FORWARD} needed to decide; read this as a "
            "progress note."
        )
    elif passed:
        verdict = (
            f"At {result.days} forward days all four conditions hold: the agent is confirmed as a complement "
            "(promotion stays the owner's decision)."
        )
    else:
        verdict = f"At {result.days} forward days not every condition holds, so the agent is not confirmed."
    table = markdown_table(["condition", "value", "limit", "holds"], checks)
    return f"{head}\n\n{verdict}\n\n{table}"


def complement_forward_report(store: Store, _args: argparse.Namespace) -> str:
    """The forward test on all stored data."""
    audit_source(AGENT_DIR)
    bars = timeframe.load_bars(store, "4h").sort_values("event_time").reset_index(drop=True)
    position = load_strategy(AGENT_DIR)(bars).clip(lower=0.0, upper=1.0)
    mine, _ = daily_returns(bars, position)
    returns, features = load(store, holdout=True)
    return forward_text(measure(returns, features, mine.rename(NAME)), returns.index.max())
