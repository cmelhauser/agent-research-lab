"""The one-shot holdout of dollar-weak and nfci-easing, and the decision it triggers.

Pre-registered in docs/research/preregistration-ensemble-holdout.md before this code existed. The agents are
run over all history from 2019-06-01 and judged from 2025-01-01. The command refuses a second run.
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
from lab.research.classical import DAILY, PER_YEAR, alpha_t, cagr
from lab.research.ensemble_two import FILTERS, build_legs
from lab.research.portfolio import CANDIDATE, ETH_DAILY, benchmark_returns
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START

AGENTS = ("dollar-weak", "nfci-easing")
STUDY = "ensemble-two-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/ensemble-holdout.md")
POOLED_ALPHA_T = 2.0


class AgentHoldout(NamedTuple):
    """One agent's holdout figures and the pre-registered verdict."""

    name: str
    days: int
    sharpe: float
    max_dd: float
    cagr: float
    alpha_t_holdout: float
    alpha_t_pooled: float
    positive_sharpe: bool
    drawdown_not_worse: bool
    pooled_significant: bool

    @property
    def confirmed(self) -> bool:
        """True only if all three pre-registered conditions hold."""
        return self.positive_sharpe and self.drawdown_not_worse and self.pooled_significant


def judge_agent(
    name: str, returns: pd.Series, bench: pd.Series, start: pd.Timestamp = HOLDOUT_START
) -> AgentHoldout:
    """The three conditions for one agent, judged from `start` on (the pooled test uses the whole history)."""
    inside = returns.index >= start
    mine, held = returns[inside], bench[inside]
    pooled = alpha_t(returns, bench)
    return AgentHoldout(
        name,
        len(mine),
        annualized_sharpe(mine, PER_YEAR),
        max_drawdown(mine),
        cagr(mine),
        alpha_t(mine, held),
        pooled,
        annualized_sharpe(mine, PER_YEAR) > 0,
        max_drawdown(mine) <= max_drawdown(held),
        pooled >= POOLED_ALPHA_T,
    )


class HoldoutResult(NamedTuple):
    """Everything one run produces."""

    agents: list[AgentHoldout]
    benchmark: AgentHoldout
    context: dict[str, tuple[float, float, float]]

    @property
    def both_confirmed(self) -> bool:
        """True when each agent met all three conditions: the trigger for the third paper account."""
        return all(a.confirmed for a in self.agents)


def holdout_test(
    btc: pd.DataFrame, eth: pd.DataFrame, series: dict[str, pd.DataFrame], start: pd.Timestamp = HOLDOUT_START
) -> HoldoutResult:
    """Run the agents over all history and judge them from `start` on."""
    legs = build_legs(btc, eth, series)
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    bench = benchmark_returns(btc, eth, returns.index)
    agents = [judge_agent(name, returns[name], bench, start) for name in AGENTS]
    ensemble = equal_mix([legs[CANDIDATE], *[legs[a] for a in AGENTS]]).returns
    inside = returns.index >= start
    context = {
        name: (annualized_sharpe(r[inside], PER_YEAR), max_drawdown(r[inside]), cagr(r[inside]))
        for name, r in (
            (CANDIDATE, returns[CANDIDATE]),
            ("ensemble (candidate and both agents)", ensemble),
            ("50/50 buy and hold", bench),
        )
    }
    return HoldoutResult(agents, judge_agent("benchmark", bench, bench, start), context)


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
    context = [[name, *values] for name, values in result.context.items()]
    decision = (
        "**Both agents are confirmed**, so the equal-weight ensemble of the candidate and the two agents "
        "becomes a third shadow paper account (simulated, no real orders), as approved in advance."
        if result.both_confirmed
        else "**Not both agents are confirmed**, so no third account is added; the owner decides next."
    )
    return "\n\n".join(
        [
            "# One-shot holdout: dollar-weak and nfci-easing",
            f"Run once on {result.agents[0].days} daily bars from {HOLDOUT_START:%Y-%m-%d}, with "
            f"{costs_bps:g} bps per side in costs. The agents, the benchmark and the three conditions were "
            "fixed before the holdout was read (`docs/research/preregistration-ensemble-holdout.md`). "
            "Conditions per agent: positive holdout Sharpe, holdout drawdown no worse than the 50/50 BTC and "
            f"ETH buy and hold, and a pooled alpha t against it of at least {POOLED_ALPHA_T:g}.",
            decision,
            markdown_table(["measure", *AGENTS], rows),
            "## Context (not part of the decision): the same dates",
            markdown_table(["strategy", "Sharpe", "max drawdown", "CAGR"], context),
            "A holdout of this length can only detect a large difference, and a macro filter changes state "
            "rarely, so the number of independent observations is small. The candidate's own holdout was "
            "spent earlier (`docs/research/results/portfolio-holdout.md`).",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the two agents once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    store = store_for(root, args)
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    result = holdout_test(btc, eth, series)
    write_report(root / RESULTS, holdout_text(result, 10.0) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat()
    with records.open("a", encoding="utf-8") as f:
        for agent in result.agents:
            row = {"candidate": agent.name, "study": STUDY, "ran_at": stamp, "confirmed": agent.confirmed}
            f.write(json.dumps({**row, **agent._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.both_confirmed else EXIT_NOT_PASSED
