"""The no-trade band (trial 57): the shadow candidate with small position adjustments skipped.

Pre-registered in docs/research/preregistration-no-trade-band.md before it was run. Per coin, the target
position replaces the current one only when either is zero or when they differ by at least 10% of the
current position; otherwise the current position is kept. Run at 10 and 60 bps per side on 2019-06-01 to
2024-12-31; supported only under the three pre-registered conditions, then run once on the holdout.
"""

from __future__ import annotations

import argparse
import json
import math
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.backtest.metrics import annualized_sharpe
from lab.data.cli import store_for
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.classical import DAILY, PER_YEAR
from lab.research.ensemble import leg_from_position, stats_row
from lab.research.improve import Leg, average
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule, yearly_rows
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START, training

BANDED = "banded candidate"
BAND = 0.10
START = pd.Timestamp("2019-06-01", tz="UTC")
COST_CASES = (("10 bps", Costs(5.0, 5.0)), ("60 bps", Costs(50.0, 10.0)))
MAX_SHARPE_LOSS, MAX_TURNOVER_SHARE = 0.05, 0.5
STUDY = "no-trade-band-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/no-trade-band-holdout.md")
COINS = (("BTC-USD", DAILY), ("ETH-USD", ETH_DAILY))


def banded(target: pd.Series, band: float = BAND) -> pd.Series:
    """Keep the current position unless the target differs by at least `band` of it (zero always acts)."""
    values = target.to_numpy(float)
    out = np.empty_like(values)
    current = 0.0
    for i, wanted in enumerate(values):
        if current == 0.0 or wanted == 0.0 or abs(wanted - current) >= band * abs(current):
            current = wanted
        out[i] = current
    return pd.Series(out, index=target.index)


def turnover_per_year(held: pd.Series) -> float:
    """Sum of absolute position changes per year (fills per unit of capital)."""
    years = len(held) / PER_YEAR
    return float(held.diff().abs().sum() / years) if years else math.nan


def legs(frames: dict[str, pd.DataFrame], costs: Costs) -> dict[str, Leg]:
    """The candidate and its banded version, both coins averaged, on common dates from START."""
    parts: dict[str, list[Leg]] = {CANDIDATE: [], BANDED: []}
    for coin, _ in COINS:
        bars = frames[coin].sort_values(EVENT_TIME).reset_index(drop=True)
        target = ensemble_rule(bars["close"]).fillna(0.0)
        parts[CANDIDATE].append(leg_from_position(bars, target, costs))
        parts[BANDED].append(leg_from_position(bars, banded(target), costs))
    out = {}
    for name, pair in parts.items():
        leg = average(pair[0], pair[1])
        index = leg.returns.index[leg.returns.index >= START]
        out[name] = Leg(leg.returns.reindex(index), leg.held.reindex(index))
    return out


class Case(NamedTuple):
    """One cost case: both strategies' figures and the turnover."""

    label: str
    sharpe: dict[str, float]
    turnover: dict[str, float]
    rows: list[list[object]]
    yearly: list[list[object]]


def run_case(frames: dict[str, pd.DataFrame], label: str, costs: Costs) -> Case:
    """Both strategies at one cost level."""
    built = legs(frames, costs)
    returns = pd.DataFrame({n: leg.returns for n, leg in built.items()})
    return Case(
        label,
        {n: annualized_sharpe(returns[n], PER_YEAR) for n in built},
        {n: turnover_per_year(leg.held) for n, leg in built.items()},
        [stats_row(n, returns[n]) for n in built],
        yearly_rows(returns),
    )


class Verdict(NamedTuple):
    """The three pre-registered conditions."""

    sharpe_at_60: bool
    turnover_halved: bool
    sharpe_at_10: bool

    @property
    def supported(self) -> bool:
        """All three hold."""
        return self.sharpe_at_60 and self.turnover_halved and self.sharpe_at_10


def judge(at_10: Case, at_60: Case) -> Verdict:
    """The pre-registered decision."""
    return Verdict(
        at_60.sharpe[BANDED] >= at_60.sharpe[CANDIDATE],
        at_10.turnover[BANDED] <= MAX_TURNOVER_SHARE * at_10.turnover[CANDIDATE],
        at_10.sharpe[BANDED] >= at_10.sharpe[CANDIDATE] - MAX_SHARPE_LOSS,
    )


def decision_text(verdict: Verdict) -> str:
    """The outcome in words."""
    rows = [
        ["at 60 bps, banded Sharpe at least the unbanded", verdict.sharpe_at_60],
        ["turnover at most half of the unbanded", verdict.turnover_halved],
        ["at 10 bps, banded Sharpe not more than 0.05 below", verdict.sharpe_at_10],
    ]
    head = (
        "**The band is supported** and is to be run once on the 2025+ holdout "
        "(`lab research band-holdout --confirm-one-shot`)."
        if verdict.supported
        else "**The band is not supported**; positions keep being adjusted daily."
    )
    return head + "\n\n" + markdown_table(["condition", "holds"], rows)


def load(store: Store, cut=training) -> dict[str, pd.DataFrame]:
    """Both coins' bars, cut by `cut`."""
    frames = {}
    for coin, dataset in COINS:
        frames[coin] = cut(store.read(dataset))
        frames[coin][EVENT_TIME] = pd.to_datetime(frames[coin][EVENT_TIME])
    return frames


def case_sections(case: Case) -> list[str]:
    """The tables for one cost level."""
    turnover = [[n, case.turnover[n]] for n in case.turnover]
    return [
        f"## {case.label} per side",
        markdown_table(["strategy", "Sharpe", "annual vol", "max DD", "CAGR"], case.rows),
        markdown_table(["strategy", "turnover per year (position changes, x capital)"], turnover),
        markdown_table(["year", CANDIDATE, BANDED], case.yearly),
    ]


def band_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study on pre-2025 data."""
    frames = load(store)
    at_10, at_60 = (run_case(frames, label, costs) for label, costs in COST_CASES)
    return "\n\n".join(
        [
            "# No-trade band on the shadow candidate",
            "Generated by `lab research band`. Pre-registered in "
            "`docs/research/preregistration-no-trade-band.md` before it was run (trial 57). The candidate's "
            f"position on each coin is replaced only when the target differs by at least {BAND:.0%} of it or "
            "either is zero. 2019-06-01 to 2024-12-31; the 2025+ holdout is not read.",
            decision_text(judge(at_10, at_60)),
            *case_sections(at_10),
            *case_sections(at_60),
        ]
    )


class HoldoutResult(NamedTuple):
    """The one-shot holdout figures."""

    days: int
    at_10: Case
    at_60: Case
    confirmed: bool


def holdout_test(store: Store, start: pd.Timestamp = HOLDOUT_START) -> HoldoutResult:
    """Both strategies over all history, judged from `start` on by the same three conditions."""
    frames = load(store, cut=lambda f: f)
    cases = []
    for label, costs in COST_CASES:
        built = legs(frames, costs)
        inside = {
            n: Leg(leg.returns[leg.returns.index >= start], leg.held[leg.held.index >= start])
            for n, leg in built.items()
        }
        returns = pd.DataFrame({n: leg.returns for n, leg in inside.items()})
        cases.append(
            Case(
                label,
                {n: annualized_sharpe(returns[n], PER_YEAR) for n in inside},
                {n: turnover_per_year(leg.held) for n, leg in inside.items()},
                [stats_row(n, returns[n]) for n in inside],
                yearly_rows(returns),
            )
        )
    at_10, at_60 = cases[0], cases[1]
    days = int((frames["BTC-USD"][EVENT_TIME] >= start).sum())
    return HoldoutResult(days, at_10, at_60, judge(at_10, at_60).supported)


def holdout_text(result: HoldoutResult) -> str:
    """The report for one holdout run."""
    head = (
        "**Confirmed**: the band is recommended as the execution rule for the pilot and the shadow paper "
        "account (nothing changes automatically)."
        if result.confirmed
        else "**Not confirmed**: positions keep being adjusted daily."
    )
    return "\n\n".join(
        [
            "# One-shot holdout: the no-trade band",
            f"Run once from {HOLDOUT_START:%Y-%m-%d} with the three conditions fixed before the holdout "
            "was read (`docs/research/preregistration-no-trade-band.md`).",
            head,
            *case_sections(result.at_10),
            *case_sections(result.at_60),
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the band once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    result = holdout_test(store_for(root, args))
    write_report(root / RESULTS, holdout_text(result) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    row = {"candidate": BANDED, "study": STUDY, "ran_at": datetime.now(UTC).isoformat()}
    row.update(
        confirmed=result.confirmed,
        sharpe_10=result.at_10.sharpe[BANDED],
        sharpe_60=result.at_60.sharpe[BANDED],
    )
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return EXIT_OK if result.confirmed else EXIT_NOT_PASSED
