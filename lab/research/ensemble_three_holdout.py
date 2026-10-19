"""The one-shot holdout of the four third-batch joiners, and the ensemble check it triggers.

Pre-registered in docs/research/preregistration-ensemble-three-holdout.md before this code existed. The agents
are run over all history from 2019-06-01 and judged from 2025-01-01. The command refuses a second run.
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
from lab.research.basket import equal_mix
from lab.research.classical import DAILY, PER_YEAR, cagr
from lab.research.ensemble import COSTS
from lab.research.ensemble_holdout import POOLED_ALPHA_T, AgentHoldout, judge_agent
from lab.research.ensemble_three import TOTAL, USDC, build_legs
from lab.research.ensemble_two import FILTERS, filter_leg
from lab.research.improve import Leg
from lab.research.portfolio import CANDIDATE, ETH_DAILY, benchmark_returns
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START

JOINERS = ("m2-accelerating", "curve-steepening", "nasdaq-trend", "usdc-share")
INPUTS = ("fred/M2SL", "fred/DGS10", "fred/DGS2", "fred/NASDAQCOM", USDC, TOTAL)
DOLLAR = "fred/DTWEXBGS"
STUDY = "ensemble-three-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/ensemble-three-holdout.md")
MIN_CONFIRMED = 2


class HoldoutResult(NamedTuple):
    """Everything one run produces."""

    agents: list[AgentHoldout]
    context: dict[str, tuple[float, float, float]]
    ensemble_passes: bool


def figures(returns: pd.Series) -> tuple[float, float, float]:
    """Sharpe, maximum drawdown and CAGR."""
    return annualized_sharpe(returns, PER_YEAR), max_drawdown(returns), cagr(returns)


def context_returns(legs: dict[str, Leg], bench: pd.Series, confirmed: list[str]) -> dict[str, pd.Series]:
    """The comparison rows: the candidate, two ensembles, dollar-weak and buy and hold (full history)."""
    return {
        CANDIDATE: legs[CANDIDATE].returns,
        "ensemble (candidate and confirmed agents)": equal_mix(
            [legs[m] for m in (CANDIDATE, *confirmed)]
        ).returns,
        "ensemble (candidate and all four)": equal_mix([legs[m] for m in (CANDIDATE, *JOINERS)]).returns,
        "dollar-weak": legs["dollar-weak"].returns,
        "50/50 buy and hold": bench,
    }


def holdout_test(
    btc: pd.DataFrame, eth: pd.DataFrame, inputs: dict[str, pd.DataFrame], start: pd.Timestamp = HOLDOUT_START
) -> HoldoutResult:
    """Run the joiners over all history and judge them from `start` on."""
    legs = build_legs(btc, eth, None, inputs, JOINERS)
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    dollar = filter_leg(btc, eth, inputs[DOLLAR], FILTERS["dollar-weak"][1], COSTS)
    legs["dollar-weak"] = Leg(dollar.returns.reindex(returns.index), dollar.held.reindex(returns.index))
    bench = benchmark_returns(btc, eth, returns.index)
    agents = [judge_agent(name, returns[name], bench, start) for name in JOINERS]
    confirmed = [a.name for a in agents if a.confirmed]
    context = {
        name: figures(r[r.index >= start]) for name, r in context_returns(legs, bench, confirmed).items()
    }
    ours, theirs = context["ensemble (candidate and confirmed agents)"], context[CANDIDATE]
    passes = len(confirmed) >= MIN_CONFIRMED and ours[0] >= theirs[0] and ours[1] <= theirs[1]
    return HoldoutResult(agents, context, passes)


def holdout_text(result: HoldoutResult, costs_bps: float) -> str:
    """The report for one holdout run."""
    rows = [
        ["Sharpe (annualised)", *[a.sharpe for a in result.agents]],
        ["max drawdown", *[a.max_dd for a in result.agents]],
        ["CAGR", *[a.cagr for a in result.agents]],
        ["alpha t, holdout only", *[a.alpha_t_holdout for a in result.agents]],
        ["alpha t, pooled over the whole history", *[a.alpha_t_pooled for a in result.agents]],
        ["confirmed", *[a.confirmed for a in result.agents]],
    ]
    confirmed = [a.name for a in result.agents if a.confirmed]
    if result.ensemble_passes:
        decision = (
            f"**Confirmed: {', '.join(f'`{n}`' for n in confirmed)}. The ensemble check passes**, so "
            "replacing the candidate in the shadow paper account with the ensemble is recommended to the "
            "owner (nothing is changed automatically)."
        )
    elif len(confirmed) >= MIN_CONFIRMED:
        decision = "**Enough agents are confirmed, but the ensemble check fails**, so nothing is recommended."
    else:
        decision = f"**Fewer than {MIN_CONFIRMED} agents are confirmed**, so nothing is recommended."
    context = [[name, *values] for name, values in result.context.items()]
    return "\n\n".join(
        [
            "# One-shot holdout: the four third-batch joiners",
            f"Run once on {result.agents[0].days} daily bars from {HOLDOUT_START:%Y-%m-%d}, with "
            f"{costs_bps:g} bps per side in costs. The agents, the benchmark and the conditions were fixed "
            "before the holdout was read (`docs/research/preregistration-ensemble-three-holdout.md`). "
            "Conditions per agent: positive holdout Sharpe, holdout drawdown no worse than the 50/50 BTC "
            f"and ETH buy and hold, and a pooled alpha t against it of at least {POOLED_ALPHA_T:g}. Ensemble "
            f"check: at least {MIN_CONFIRMED} agents confirmed, and the ensemble's holdout Sharpe no lower "
            "and drawdown no larger than the candidate's.",
            decision,
            markdown_table(["measure", *JOINERS], rows),
            "## Context (not part of the decision): the same dates",
            markdown_table(["strategy", "Sharpe", "max drawdown", "CAGR"], context),
            "A holdout of this length can only detect a large difference, and a macro filter changes state "
            "rarely, so the number of independent observations is small.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the four joiners once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    store = store_for(root, args)
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    inputs = {dataset: store.read(dataset) for dataset in (*INPUTS, DOLLAR)}
    result = holdout_test(btc, eth, inputs)
    write_report(root / RESULTS, holdout_text(result, 10.0) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat()
    with records.open("a", encoding="utf-8") as f:
        for agent in result.agents:
            row = {"candidate": agent.name, "study": STUDY, "ran_at": stamp, "confirmed": agent.confirmed}
            f.write(json.dumps({**row, **agent._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.ensemble_passes else EXIT_NOT_PASSED
