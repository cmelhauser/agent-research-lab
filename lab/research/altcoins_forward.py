"""The forward test of `four-coin` and `xrp-sol-trend` on the days after the spent holdout (trials 159, 160).

Pre-registered in docs/research/preregistration-altcoins-forward.md. Reports only the days from 2026-10-01;
it says "too few days" below 60 and decides nothing before 120 forward days.
"""

from __future__ import annotations

import argparse
import math

import pandas as pd

from lab.backtest.metrics import max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.altcoins import COIN_DATASETS, build_legs
from lab.research.classical import PER_YEAR
from lab.research.moments import judge_all
from lab.research.portfolio import CANDIDATE
from lab.research.report import markdown_table
from lab.research.split import training

FORWARD_START = pd.Timestamp("2026-10-01", tz="UTC")
AGENTS = ("four-coin", "xrp-sol-trend")
MIN_DAYS, DECISION_DAYS = 60, 120
OWN_TRIALS = 5  # the four altcoin agents plus this study's two, less the one counted in both


def sharpe_of(returns: pd.Series) -> float:
    """Annualised Sharpe of a daily series (zero when flat)."""
    spread = returns.std(ddof=1)
    return float(returns.mean() / spread * math.sqrt(PER_YEAR)) if spread > 0 else 0.0


def forward_frame(store: Store) -> tuple[pd.DataFrame, pd.Timestamp]:
    """The candidate's and the two agents' daily returns from FORWARD_START on all stored data, and the last
    day every coin has."""
    frames = {product: store.read(dataset) for product, dataset in COIN_DATASETS.items()}
    for frame in frames.values():
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    legs = build_legs(frames)
    returns = pd.DataFrame({name: legs[name].returns for name in (CANDIDATE, *AGENTS)})
    last = min(pd.Timestamp(f[EVENT_TIME].max()) for f in frames.values())
    return returns[returns.index >= FORWARD_START], last


def supported(frame: pd.DataFrame, agent: str) -> bool:
    """The pre-registered test: positive Sharpe, drawdown no larger and Sharpe above the candidate's."""
    mine, base = frame[agent], frame[CANDIDATE]
    return bool(
        sharpe_of(mine) > 0 and max_drawdown(mine) <= max_drawdown(base) and sharpe_of(mine) > sharpe_of(base)
    )


def development_rows(store: Store) -> list[list[object]]:
    """Descriptive: the agents' 2021-2024 Sharpe and Deflated Sharpe at their own family's trial count."""
    frames = {product: training(store.read(dataset)) for product, dataset in COIN_DATASETS.items()}
    for frame in frames.values():
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    legs = build_legs(frames)
    returns = pd.DataFrame({name: legs[name].returns for name in (CANDIDATE, *AGENTS)})
    judged = {j.verdict.name: j for j in judge_all(returns, AGENTS, OWN_TRIALS)}
    return [[CANDIDATE, sharpe_of(returns[CANDIDATE]), "", ""]] + [
        [name, sharpe_of(returns[name]), judged[name].verdict.p_better, judged[name].verdict.dsr]
        for name in AGENTS
    ]


def forward_text(frame: pd.DataFrame, last_day: pd.Timestamp, development: list[list[object]]) -> str:
    """The report: a waiting note or the forward table, then the descriptive development rows."""
    head = "# The altcoin agents going forward"
    context = "\n\n".join(
        [
            "## Development context (2021-2024, descriptive; never evidence for adoption)",
            markdown_table(
                ["agent", "Sharpe", "P(Sharpe > candidate)", f"Deflated Sharpe at {OWN_TRIALS} trials"],
                development,
            ),
        ]
    )
    if len(frame) < MIN_DAYS:
        return (
            f"{head}\n\nToo few days: {len(frame)} forward days since {FORWARD_START:%Y-%m-%d} (every "
            f"coin has data to {last_day:%Y-%m-%d}; the minimum is {MIN_DAYS}). Rerun after the next "
            f"month's archive is fetched.\n\n{context}"
        )
    rows = [[c, sharpe_of(frame[c]), max_drawdown(frame[c]), float(frame[c].sum())] for c in frame]
    table = markdown_table(["strategy", "Sharpe", "max DD", "total return"], rows)
    if len(frame) >= DECISION_DAYS:
        verdict = "; ".join(
            f"`{a}` is {'supported' if supported(frame, a) else 'not supported'}" for a in AGENTS
        )
        verdict = f"At {len(frame)} forward days: {verdict}."
    else:
        verdict = (
            f"{len(frame)} forward days is below the {DECISION_DAYS} needed for the comparison; read this as "
            "a progress note."
        )
    span = f"{frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d}"
    return f"{head}\n\n{len(frame)} days from {span}. {verdict}\n\n{table}\n\n{context}"


def altcoins_forward_report(store: Store, _args: argparse.Namespace) -> str:
    """The forward test on all stored data."""
    frame, last = forward_frame(store)
    return forward_text(frame, last, development_rows(store))
