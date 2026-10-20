"""The one-shot holdout of `sol-trend` and its ensemble with the candidate.

Pre-registered in docs/research/preregistration-altcoins-holdout.md before this code existed. The agent runs
over all history from 2021-01-01 and is judged from 2025-01-01. Running needs the owner's go-ahead and the
`--confirm-one-shot` flag; the command refuses a second run.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.cli import store_for
from lab.data.store import EVENT_TIME
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.altcoins import COIN_DATASETS, HIGH_COSTS, build_legs
from lab.research.basket import equal_mix
from lab.research.classical import PER_YEAR, cagr
from lab.research.ensemble import COSTS
from lab.research.ensemble_holdout import POOLED_ALPHA_T, AgentHoldout, judge_agent
from lab.research.portfolio import CANDIDATE, benchmark_returns, held_returns
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START

AGENT = "sol-trend"
STUDY = "altcoins-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/altcoins-holdout.md")
ENSEMBLE = "ensemble (candidate and sol-trend)"


class HoldoutResult(NamedTuple):
    """Everything one run produces."""

    agent: AgentHoldout
    context: dict[str, tuple[float, float, float]]
    ensemble_passes: bool


def figures(returns: pd.Series) -> tuple[float, float, float]:
    """Sharpe, maximum drawdown and CAGR."""
    return annualized_sharpe(returns, PER_YEAR), max_drawdown(returns), cagr(returns)


def holdout_test(frames: dict[str, pd.DataFrame], start: pd.Timestamp = HOLDOUT_START) -> HoldoutResult:
    """Run the candidate and `sol-trend` over all history and judge them from `start` on."""
    legs = build_legs(frames, COSTS)
    dear = build_legs(frames, HIGH_COSTS)
    index = legs[AGENT].returns.index
    bench = benchmark_returns(frames["BTC-USD"], frames["ETH-USD"], index)
    agent = judge_agent(AGENT, legs[AGENT].returns, bench, start)
    mix = equal_mix([legs[CANDIDATE], legs[AGENT]]).returns
    rows = {
        CANDIDATE: legs[CANDIDATE].returns,
        AGENT: legs[AGENT].returns,
        ENSEMBLE: mix,
        f"{AGENT} at 30 bps per side": dear[AGENT].returns,
        "SOL buy and hold": held_returns(frames["SOL-USD"], index),
        "50/50 BTC and ETH buy and hold": bench,
    }
    context = {name: figures(r[r.index >= start]) for name, r in rows.items()}
    ours, theirs = context[ENSEMBLE], context[CANDIDATE]
    return HoldoutResult(agent, context, agent.confirmed and ours[0] >= theirs[0] and ours[1] <= theirs[1])


def holdout_text(result: HoldoutResult) -> str:
    """The report for one holdout run."""
    agent = result.agent
    if result.ensemble_passes:
        decision = (
            f"**`{AGENT}` is confirmed and the ensemble check passes**, so a SOL leg is recommended to the "
            "owner (nothing is changed automatically; it still needs a paper account of its own)."
        )
    elif agent.confirmed:
        decision = f"**`{AGENT}` is confirmed, but the ensemble check fails**, so nothing is recommended."
    else:
        decision = f"**`{AGENT}` is not confirmed**, so nothing is recommended."
    rows = [
        ["Sharpe (annualised)", agent.sharpe],
        ["max drawdown", agent.max_dd],
        ["CAGR", agent.cagr],
        ["alpha t, holdout only", agent.alpha_t_holdout],
        ["alpha t, pooled over the whole history", agent.alpha_t_pooled],
        ["confirmed", agent.confirmed],
    ]
    context = [[name, *values] for name, values in result.context.items()]
    return "\n\n".join(
        [
            "# One-shot holdout: sol-trend",
            f"Run once on {agent.days} daily bars from {HOLDOUT_START:%Y-%m-%d} at 10 bps per side. Fixed "
            "before the holdout was read (`docs/research/preregistration-altcoins-holdout.md`): positive "
            "holdout Sharpe, holdout drawdown no worse than the 50/50 BTC and ETH buy and hold, pooled alpha "
            f"t against it of at least {POOLED_ALPHA_T:g}; ensemble check: confirmed, and the ensemble's "
            "holdout Sharpe no lower and drawdown no larger than the candidate's.",
            decision,
            markdown_table(["measure", AGENT], rows),
            "## Context (not part of the decision): the same dates",
            markdown_table(["strategy", "Sharpe", "max drawdown", "CAGR"], context),
            "About 21 months of one regime; SOL was named by the owner in 2026 knowing it survived, so a "
            "pass does not remove survivorship from the choice.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run `sol-trend` once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    store = store_for(root, args)
    frames = {product: store.read(dataset) for product, dataset in COIN_DATASETS.items()}
    for frame in frames.values():
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    result = holdout_test(frames)
    write_report(root / RESULTS, holdout_text(result) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "candidate": AGENT,
        "study": STUDY,
        "ran_at": datetime.now(UTC).isoformat(),
        "ensemble_passes": result.ensemble_passes,
    }
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**row, **result.agent._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.ensemble_passes else EXIT_NOT_PASSED
