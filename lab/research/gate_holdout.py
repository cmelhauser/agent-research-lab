"""The one-shot holdout of `gate-trailing` as a risk reducer.

Pre-registered in docs/research/preregistration-gate-holdout.md before this code existed. The gate is run
walk-forward from 2025-01-01 on every pool agent's own 2025+ returns, with refits on all earlier data, and
compared with the current equal-vote swarm. The command refuses a second run and needs `--confirm-one-shot`.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import annualized_sharpe
from lab.data.cli import store_for
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.classical import PER_YEAR
from lab.research.gate import SWARM, VARIANTS, baselines, load, net_returns, stats_row, walk_forward
from lab.research.moments import judge_all
from lab.research.portfolio import yearly_rows
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START

AGENT = VARIANTS[0]
STUDY = "gate-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/gate-holdout.md")
N_TRIALS = 78
MAX_VOL_RATIO, MIN_P_NOT_WORSE = 0.90, 0.40


class HoldoutResult(NamedTuple):
    """The four pre-registered conditions and the figures behind them."""

    vol_ratio: float
    drawdown_ok: bool
    sharpe_gate: float
    sharpe_swarm: float
    p_better: float
    frame: pd.DataFrame

    @property
    def confirmed(self) -> bool:
        """All four conditions hold."""
        return bool(
            self.vol_ratio <= MAX_VOL_RATIO
            and self.drawdown_ok
            and self.sharpe_gate >= self.sharpe_swarm
            and self.p_better >= MIN_P_NOT_WORSE
        )


def holdout_test(
    returns: pd.DataFrame, features: pd.DataFrame, start: pd.Timestamp = HOLDOUT_START
) -> HoldoutResult:
    """Run the three gates walk-forward from `start` and judge `gate-trailing` against the swarm."""
    nets = {v: net_returns(walk_forward(v, returns, features, start).weights, returns) for v in VARIANTS}
    frame = pd.concat([baselines(returns, start), pd.DataFrame(nets)], axis=1).dropna()
    judged = judge_all(frame[[SWARM, AGENT]], (AGENT,), N_TRIALS, base=SWARM)[0]
    return HoldoutResult(
        judged.vol_ratio,
        bool(judged.verdict.drawdown_ok),
        annualized_sharpe(frame[AGENT], PER_YEAR),
        annualized_sharpe(frame[SWARM], PER_YEAR),
        float(judged.verdict.p_better),
        frame,
    )


def holdout_text(result: HoldoutResult) -> str:
    """The report for one holdout run."""
    frame = result.frame
    decision = (
        f"**`{AGENT}` is confirmed as a risk reducer.** Replacing the swarm's equal votes with it is "
        "recommended to the owner (nothing is changed automatically)."
        if result.confirmed
        else f"**`{AGENT}` is not confirmed**, so the swarm keeps equal votes and the gate is closed."
    )
    gap, vol_limit = result.sharpe_gate - result.sharpe_swarm, f"{MAX_VOL_RATIO:g} times the swarm's"
    conditions = [
        [f"volatility at most {vol_limit}", result.vol_ratio, result.vol_ratio <= MAX_VOL_RATIO],
        ["maximum drawdown no larger than the swarm's", "-", result.drawdown_ok],
        ["Sharpe at least the swarm's (difference shown)", gap, gap >= 0],
        [
            f"P(Sharpe beats the swarm's) at least {MIN_P_NOT_WORSE:g}",
            result.p_better,
            result.p_better >= MIN_P_NOT_WORSE,
        ],
    ]
    return "\n\n".join(
        [
            "# One-shot holdout: gate-trailing as a risk reducer",
            f"Run once on {len(frame)} days from {frame.index.min():%Y-%m-%d} to "
            f"{frame.index.max():%Y-%m-%d}. "
            "Fixed before the holdout was read (`docs/research/preregistration-gate-holdout.md`). The pool "
            "agents' own 2025+ results were already known; the gate's combination of them was not.",
            decision,
            markdown_table(["condition", "value", "holds"], conditions),
            "## The same days (context, not part of the decision)",
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [stats_row(c, frame[c]) for c in frame],
            ),
            "## Sharpe by calendar year",
            markdown_table(["year", *frame.columns], yearly_rows(frame)),
            "About 21 months of one regime; a pass would show the gate reduced risk without costing Sharpe "
            "in this window, not that it will keep doing so.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run `gate-trailing` once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    returns, features = load(store_for(root, args), holdout=True)
    result = holdout_test(returns, features, HOLDOUT_START)
    write_report(root / RESULTS, holdout_text(result) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "candidate": AGENT,
        "study": STUDY,
        "ran_at": datetime.now(UTC).isoformat(),
        "confirmed": result.confirmed,
        "vol_ratio": result.vol_ratio,
        "drawdown_ok": result.drawdown_ok,
        "sharpe": result.sharpe_gate,
        "sharpe_swarm": result.sharpe_swarm,
        "p_better": result.p_better,
        "days": len(result.frame),
    }
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return EXIT_OK if result.confirmed else EXIT_NOT_PASSED
