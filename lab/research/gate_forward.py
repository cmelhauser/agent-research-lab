"""The forward test: the gate and its candidates on the days after the holdout ended.

Pre-registered in docs/research/preregistration-gate-next.md. Reruns the pool and the walk-forward gate on all
stored data and reports only the days from 2026-10-01. Rerun it monthly, after Binance publishes the month's
archive; it says "too few days" below 60 days, and no decision is taken before 120 forward days.
"""

from __future__ import annotations

import argparse

import pandas as pd

from lab.data.store import Store
from lab.research.gate import SWARM, VARIANTS, baselines, load, net_returns, stats_row, walk_forward
from lab.research.report import markdown_table
from lab.research.variants import PARITY, thread_parity

FORWARD_START = pd.Timestamp("2026-10-01", tz="UTC")
MIN_DAYS, DECISION_DAYS = 60, 120


def forward_frame(returns: pd.DataFrame, features: pd.DataFrame) -> pd.DataFrame:
    """The candidates' net returns from FORWARD_START (empty before any forward day exists)."""
    if returns.index.max() < FORWARD_START:
        return pd.DataFrame()
    gate = net_returns(walk_forward(VARIANTS[0], returns, features, FORWARD_START).weights, returns)
    parity = net_returns(thread_parity(returns, FORWARD_START), returns)
    base = baselines(returns, FORWARD_START)
    return pd.concat([base, pd.DataFrame({VARIANTS[0]: gate, PARITY: parity})], axis=1).dropna()


def forward_text(frame: pd.DataFrame, last_day: pd.Timestamp) -> str:
    """The report: a waiting note, a table, or the table and the pre-registered comparison."""
    head = "# The gate going forward"
    if len(frame) < MIN_DAYS:
        return (
            f"{head}\n\nToo few days: {len(frame)} forward days since {FORWARD_START:%Y-%m-%d} (every pool "
            f"agent has data to {last_day:%Y-%m-%d}; the minimum is {MIN_DAYS}). Rerun after the next "
            "month's archive is fetched."
        )
    table = markdown_table(
        ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"], [stats_row(c, frame[c]) for c in frame]
    )
    gate, swarm = frame[VARIANTS[0]], frame[SWARM]
    holds = bool(gate.std() < 0.9 * swarm.std() and gate.mean() / gate.std() >= swarm.mean() / swarm.std())
    if len(frame) >= DECISION_DAYS:
        word = "holds" if holds else "does not hold"
        verdict = (
            f"At {len(frame)} forward days the pre-registered comparison (lower volatility than the swarm "
            f"without a lower Sharpe) {word}."
        )
    else:
        verdict = (
            f"{len(frame)} forward days is below the {DECISION_DAYS} needed for the comparison; read this "
            "as a progress note."
        )
    span = f"{frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d}"
    return f"{head}\n\n{len(frame)} days from {span}. {verdict}\n\n{table}"


def gate_forward_report(store: Store, _args: argparse.Namespace) -> str:
    """The forward test on all stored data."""
    returns, features = load(store, holdout=True)
    return forward_text(forward_frame(returns, features), returns.index.max())
