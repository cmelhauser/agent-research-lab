"""The one-shot holdout of the BTC "longs crowded" filter.

Pre-registered in docs/research/preregistration-derivs-holdout.md before this code existed, under holdout
rule v2 (docs/research/preregistration-holdout-rule-v2.md): every condition is judged on the holdout days
alone. A "started" row is written to the holdout records before anything is computed, a second run is
refused, and the command needs `--confirm-one-shot`.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.cli import store_for
from lab.data.store import Store
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.classical import PER_YEAR, cagr
from lab.research.derivs_filters import MAX_FLAGGED, Variant, raw_daily, run_variant
from lab.research.holdout_rule import claim, finish, positive_share
from lab.research.ict_revisit import coin_bars
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START
from lab.research.stress import bootstrap

STUDY = "derivs-holdout"
CANDIDATE = Variant("BTC longs crowded (daily)", "longs", 1, "daily", "BTC")
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/derivs-holdout.md")
SEED = 20261027
FAMILY = "derivs-filters"
MIN_POSITIVE_SHARE, MIN_P_BETTER = 0.80, 0.50


class Result(NamedTuple):
    """The pre-registered figures on the holdout days."""

    days: int
    sharpe: float
    base_sharpe: float
    cagr: float
    drawdown: float
    base_drawdown: float
    positive_share: float
    p_better: float
    flagged_share: float
    last_day: pd.Timestamp

    @property
    def conditions(self) -> list[tuple[str, bool]]:
        """The six pre-registered conditions with whether each holds."""
        return [
            ("filtered Sharpe and CAGR above zero", self.sharpe > 0 and self.cagr > 0),
            ("Sharpe at least the base rule's", self.sharpe >= self.base_sharpe),
            ("drawdown no larger than the base rule's", self.drawdown <= self.base_drawdown),
            (
                f"at least {MIN_POSITIVE_SHARE:.0%} of bootstrap resamples with Sharpe above zero",
                self.positive_share >= MIN_POSITIVE_SHARE,
            ),
            (f"P(Sharpe higher than the base's) at least {MIN_P_BETTER:g}", self.p_better >= MIN_P_BETTER),
            (f"flagged on at most {MAX_FLAGGED:.0%} of days", self.flagged_share <= MAX_FLAGGED),
        ]

    @property
    def label(self) -> str:
        """confirmed (v2), not rejected (v1) or rejected."""
        held = [ok for _, ok in self.conditions]
        if all(held):
            return "confirmed (v2)"
        return "not rejected (v1)" if held[1] and held[2] and held[4] else "rejected"


def _everything(frame: pd.DataFrame) -> pd.DataFrame:
    """No cut: the holdout days are read."""
    return frame


def holdout_test(store: Store, start: pd.Timestamp = HOLDOUT_START) -> Result:
    """The filter and its base on the days from `start`, using every day of history for warm-up."""
    raw = raw_daily(store, "BTC", _everything)
    bars = coin_bars(store, "BTC", "1d", _everything)
    out, held = run_variant(CANDIDATE, raw, bars, start)
    mine = out.daily.loc[held.index]
    common = held.index
    return Result(
        len(common),
        annualized_sharpe(mine, PER_YEAR),
        annualized_sharpe(held, PER_YEAR),
        cagr(mine),
        max_drawdown(mine),
        max_drawdown(held),
        positive_share(mine.to_numpy(), SEED),
        bootstrap(mine.to_numpy(), held.to_numpy()).p_better_sharpe,
        float(len(out.flagged) / len(common)),
        common.max(),
    )


def holdout_text(result: Result) -> str:
    """The report for the one run."""
    rows = [[name, "yes" if ok else "no"] for name, ok in result.conditions]
    figures = [
        ["days", result.days],
        ["filtered Sharpe / base Sharpe", f"{result.sharpe:.3f} / {result.base_sharpe:.3f}"],
        ["CAGR (filtered)", result.cagr],
        ["max drawdown, filtered / base", f"{result.drawdown:.3f} / {result.base_drawdown:.3f}"],
        ["bootstrap share with Sharpe above zero", result.positive_share],
        ["P(filtered Sharpe higher than base)", result.p_better],
        ["share of days flagged", result.flagged_share],
    ]
    return "\n\n".join(
        [
            "# One-shot holdout: the BTC longs-crowded filter",
            f"Run once on {result.days} days from {HOLDOUT_START:%Y-%m-%d} to {result.last_day:%Y-%m-%d}. "
            "Fixed before the code existed (`docs/research/preregistration-derivs-holdout.md`), "
            "holdout rule v2: every condition on the holdout days alone.",
            f"**Label: {result.label}.**",
            markdown_table(["condition", "holds"], rows),
            markdown_table(["figure", "value"], figures),
            "About 21 months of one regime: a pass would show the filter "
            "did not hurt and probably helped in this window, not that it will keep doing so.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the filter once on the holdout; claims the family first (holdout rule v2) and refuses a rerun."""
    stamp = claim(root, STUDY, FAMILY, CANDIDATE.name, args.confirm_one_shot)
    result = holdout_test(store_for(root, args), HOLDOUT_START)
    write_report(root / RESULTS, holdout_text(result) + "\n")
    started = {"study": STUDY, "family": FAMILY, "candidate": CANDIDATE.name, "ran_at": stamp}
    outcome = {"label": result.label, "days": result.days, "sharpe": result.sharpe}
    finish(root, started, outcome | {"base_sharpe": result.base_sharpe})
    return EXIT_OK if result.label == "confirmed (v2)" else EXIT_NOT_PASSED
