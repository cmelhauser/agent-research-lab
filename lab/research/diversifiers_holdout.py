"""The one-shot holdout of the three diversifier sleeves, and the ensemble check it triggers.

Pre-registered in docs/research/preregistration-diversifiers-holdout.md before this code existed. The sleeves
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
from lab.research.classical import DAILY, PER_YEAR, cagr
from lab.research.diversifiers import (
    BUCKET,
    CASH,
    MAX_WEEKLY_CORR,
    RULES,
    SLEEVES,
    build_returns,
    load_prices,
    weekly,
)
from lab.research.ensemble_two import FILTERS
from lab.research.portfolio import ETH_DAILY, benchmark_returns
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START

STUDY = "diversifiers-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/diversifiers-holdout.md")
MAX_SHARPE_GAP = 0.25


class SleeveHoldout(NamedTuple):
    """One sleeve's holdout figures and the pre-registered verdict."""

    name: str
    days: int
    sharpe: float
    max_dd: float
    cagr: float
    corr_bucket: float
    corr_buy_hold: float
    positive_sharpe: bool
    uncorrelated: bool

    @property
    def confirmed(self) -> bool:
        """True only if both pre-registered conditions hold."""
        return self.positive_sharpe and self.uncorrelated


class HoldoutResult(NamedTuple):
    """Everything one run produces."""

    sleeves: list[SleeveHoldout]
    bucket: tuple[float, float, float]
    ensemble: tuple[float, float, float] | None
    ensemble_passes: bool


def figures(returns: pd.Series) -> tuple[float, float, float]:
    """Sharpe, maximum drawdown and CAGR."""
    return annualized_sharpe(returns, PER_YEAR), max_drawdown(returns), cagr(returns)


def judge_sleeve(name: str, returns: pd.Series, bucket: pd.Series, buy_hold: pd.Series) -> SleeveHoldout:
    """The two conditions for one sleeve over the holdout window (all series already cut to it)."""
    sharpe, drawdown, growth = figures(returns)
    corr = float(weekly(returns).corr(weekly(bucket)))
    return SleeveHoldout(
        name,
        len(returns),
        sharpe,
        drawdown,
        growth,
        corr,
        float(weekly(returns).corr(weekly(buy_hold))),
        sharpe > 0,
        corr <= MAX_WEEKLY_CORR,
    )


def holdout_test(
    btc: pd.DataFrame,
    eth: pd.DataFrame,
    series: dict[str, pd.DataFrame],
    prices: dict[str, pd.Series],
    start: pd.Timestamp = HOLDOUT_START,
) -> HoldoutResult:
    """Run the sleeves over all history and judge them from `start` on."""
    returns = build_returns(btc, eth, series, prices)
    returns = returns[returns.index >= start]
    buy_hold = benchmark_returns(btc, eth, returns.index)
    sleeves = [judge_sleeve(name, returns[name], returns[BUCKET], buy_hold) for name in SLEEVES]
    confirmed = [s.name for s in sleeves if s.confirmed]
    bucket = figures(returns[BUCKET])
    ensemble = figures(returns[[BUCKET, *confirmed]].mean(axis=1)) if confirmed else None
    passes = bool(ensemble) and ensemble[1] <= bucket[1] and ensemble[0] >= bucket[0] - MAX_SHARPE_GAP
    return HoldoutResult(sleeves, bucket, ensemble, passes)


def holdout_text(result: HoldoutResult, costs_bps: float) -> str:
    """The report for one holdout run."""
    rows = [
        ["Sharpe (annualised)", *[s.sharpe for s in result.sleeves]],
        ["max drawdown", *[s.max_dd for s in result.sleeves]],
        ["CAGR", *[s.cagr for s in result.sleeves]],
        ["weekly correlation with the crypto bucket", *[s.corr_bucket for s in result.sleeves]],
        [
            "weekly correlation with 50/50 BTC and ETH buy and hold",
            *[s.corr_buy_hold for s in result.sleeves],
        ],
        ["confirmed", *[s.confirmed for s in result.sleeves]],
    ]
    confirmed = [s.name for s in result.sleeves if s.confirmed]
    if not confirmed:
        decision = "**No sleeve is confirmed**, so nothing is recommended."
    elif result.ensemble_passes:
        decision = (
            f"**Confirmed: {', '.join(f'`{n}`' for n in confirmed)}. The ensemble check passes**, so the "
            "confirmed sleeves are recommended to the owner as simulated paper accounts (none is added "
            "automatically)."
        )
    else:
        decision = "**Some sleeves are confirmed, but the ensemble check fails**, so nothing is recommended."
    context = [["crypto bucket", *result.bucket]]
    if result.ensemble:
        context.append(["ensemble (bucket and confirmed sleeves)", *result.ensemble])
    return "\n\n".join(
        [
            "# One-shot holdout: the diversifier sleeves",
            f"Run once on {result.sleeves[0].days} calendar days from {HOLDOUT_START:%Y-%m-%d}, with "
            f"{costs_bps:g} bps per side in costs. The sleeves and the conditions were fixed before the "
            "holdout was read (`docs/research/preregistration-diversifiers-holdout.md`). Conditions per "
            "sleeve: a positive holdout Sharpe and a weekly correlation with the crypto bucket of at most "
            f"{MAX_WEEKLY_CORR}. The choice of sleeves was informed by a research agent's look at 2025-26 "
            "prices, so this test is partly contaminated.",
            decision,
            markdown_table(["measure", *SLEEVES], rows),
            "## Context: the same dates",
            markdown_table(["strategy", "Sharpe", "max drawdown", "CAGR"], context),
            "Ensemble check: holdout maximum drawdown no larger than the bucket's and Sharpe not more than "
            f"{MAX_SHARPE_GAP} below it.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the three sleeves once on the holdout; refuses a second run."""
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
    tickers = {t for rule in RULES.values() for t, _, _ in rule} | {CASH}
    result = holdout_test(btc, eth, series, {t: load_prices(store, t) for t in tickers})
    write_report(root / RESULTS, holdout_text(result, 10.0) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).isoformat()
    with records.open("a", encoding="utf-8") as f:
        for sleeve in result.sleeves:
            row = {"candidate": sleeve.name, "study": STUDY, "ran_at": stamp, "confirmed": sleeve.confirmed}
            f.write(json.dumps({**row, **sleeve._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.ensemble_passes else EXIT_NOT_PASSED
