"""Portfolio study: does averaging window lengths, or adding ETH, improve sma100+voltarget?

Pre-registered in docs/research/preregistration-portfolio.md before any candidate was run. Three candidates
are compared with the incumbent over exactly the same pre-2025 dates, with a block bootstrap and a fixed
decision rule. The 2025+ holdout is not read here.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, deflated_sharpe, max_drawdown, sharpe
from lab.data.cli import store_for
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.classical import DAILY, PER_YEAR, alpha_t, cagr, sma_trend, vol_target
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START, training
from lab.research.stress import BASE_COSTS, bootstrap

ETH_DAILY = "coinbase/candles/ETH-USD/86400"
ENSEMBLE_WINDOWS = (50, 100, 150, 200)
INCUMBENT = "sma100+voltarget"
CANDIDATES = ("btc-ensemble", "btc+eth", "btc+eth-ensemble")
N_TRIALS = 13  # the ten classical rules plus these three
MIN_P_BETTER = 0.80
MIN_DSR = 0.75


def single_rule(close: pd.Series) -> pd.Series:
    """The incumbent: SMA 100 trend times volatility targeting."""
    return sma_trend(close, 100) * vol_target(close)


def ensemble_rule(close: pd.Series) -> pd.Series:
    """Mean of the SMA 50/100/150/200 trend indicators times volatility targeting."""
    trend = pd.concat([sma_trend(close, w) for w in ENSEMBLE_WINDOWS], axis=1).mean(axis=1)
    return trend * vol_target(close)


def leg_returns(frame: pd.DataFrame, rule: Callable[[pd.Series], pd.Series], costs: Costs) -> pd.Series:
    """Daily net returns of one rule on one asset's bars, indexed by event time."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    return backtest(bars, rule(bars["close"]), costs).returns


def candidate_returns(btc: pd.DataFrame, eth: pd.DataFrame, costs: Costs = BASE_COSTS) -> pd.DataFrame:
    """Daily returns of the incumbent and the three candidates on their common dates."""
    legs = pd.DataFrame(
        {
            "btc_single": leg_returns(btc, single_rule, costs),
            "btc_ensemble": leg_returns(btc, ensemble_rule, costs),
            "eth_single": leg_returns(eth, single_rule, costs),
            "eth_ensemble": leg_returns(eth, ensemble_rule, costs),
        }
    ).dropna()
    return pd.DataFrame(
        {
            INCUMBENT: legs["btc_single"],
            "btc-ensemble": legs["btc_ensemble"],
            "btc+eth": (legs["btc_single"] + legs["eth_single"]) / 2,
            "btc+eth-ensemble": (legs["btc_ensemble"] + legs["eth_ensemble"]) / 2,
        }
    )


def held_returns(frame: pd.DataFrame, index: pd.Index) -> pd.Series:
    """Buy and hold (no costs) on the given dates."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0)).returns
    return held.reindex(index)


class Verdict(NamedTuple):
    """One candidate against the incumbent under the pre-registered rule."""

    name: str
    p_better: float
    low: float
    high: float
    drawdown_ok: bool
    dsr: float
    qualifies: bool


def judge(
    returns: pd.DataFrame,
    base: str = INCUMBENT,
    names: tuple[str, ...] = CANDIDATES,
    n_trials: int = N_TRIALS,
) -> list[Verdict]:
    """Apply the decision rule to every candidate against `base`."""
    variance = max(float(np.var([sharpe(returns[c]) for c in returns], ddof=1)), 1.0 / len(returns))
    reference = returns[base]
    out = []
    for name in names:
        boot = bootstrap(returns[name].to_numpy(), reference.to_numpy())
        dsr = deflated_sharpe(returns[name], n_trials, variance)
        drawdown_ok = max_drawdown(returns[name]) <= max_drawdown(reference)
        ok = boot.p_better_sharpe >= MIN_P_BETTER and drawdown_ok and dsr >= MIN_DSR
        low, high = boot.sharpe_diff_low, boot.sharpe_diff_high
        out.append(Verdict(name, boot.p_better_sharpe, low, high, drawdown_ok, dsr, ok))
    return out


def chosen(verdicts: list[Verdict]) -> Verdict | None:
    """The qualifying candidate with the highest bootstrap probability, if any."""
    qualified = [v for v in verdicts if v.qualifies]
    return max(qualified, key=lambda v: v.p_better) if qualified else None


def summary_rows(returns: pd.DataFrame, benchmarks: dict[str, pd.Series]) -> list[list[object]]:
    """Sharpe, drawdown and CAGR of every strategy and benchmark on the same dates."""
    series = {**{c: returns[c] for c in returns}, **benchmarks}
    return [[name, annualized_sharpe(r, PER_YEAR), max_drawdown(r), cagr(r)] for name, r in series.items()]


def yearly_rows(returns: pd.DataFrame) -> list[list[object]]:
    """Annualised Sharpe of every strategy in each calendar year."""
    rows = []
    for year, group in returns.groupby(returns.index.year):
        rows.append([int(year), *[annualized_sharpe(group[c], PER_YEAR) for c in returns]])
    return rows


def decision_text(verdicts: list[Verdict]) -> str:
    """The pre-registered outcome in words."""
    winner = chosen(verdicts)
    if winner is None:
        return (
            "**No candidate qualifies; the incumbent stays.** The result is negative: neither averaging "
            "window lengths nor adding ETH met the pre-registered bar."
        )
    return (
        f"**`{winner.name}` qualifies** (the highest bootstrap probability among those that met all three "
        "conditions). It replaces the incumbent in paper trading as a shadow account, and still has to pass "
        "its own one-shot 2025+ holdout before anything further."
    )


def portfolio_report(store: Store, _args: argparse.Namespace) -> str:
    """The full pre-registered comparison on pre-2025 daily bars."""
    btc = training(store.read(DAILY))
    eth = training(store.read(ETH_DAILY))
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    returns = candidate_returns(btc, eth)
    benchmarks = {
        "BTC buy and hold": held_returns(btc, returns.index),
        "ETH buy and hold": held_returns(eth, returns.index),
    }
    verdicts = judge(returns)
    first, last = returns.index.min(), returns.index.max()
    return "\n\n".join(
        [
            "# Portfolio study: averaging windows and adding ETH",
            "Generated by `lab research portfolio`. Pre-registered in "
            "`docs/research/preregistration-portfolio.md` before any candidate was run. "
            f"{len(returns)} daily bars, {first:%Y-%m-%d} to {last:%Y-%m-%d}, the same dates for every row. "
            "10 bps per side; rebalancing between the two assets is assumed free. "
            "The 2025+ holdout is not read.",
            decision_text(verdicts),
            "## Headline numbers",
            markdown_table(["strategy", "Sharpe", "max DD", "CAGR"], summary_rows(returns, benchmarks)),
            f"## Against the incumbent (bootstrap, {N_TRIALS} trials for the Deflated Sharpe)",
            markdown_table(
                [
                    "candidate",
                    "P(Sharpe > incumbent)",
                    "5% of Sharpe diff",
                    "95% of Sharpe diff",
                    "drawdown no larger",
                    "DSR",
                    "qualifies",
                ],
                [[v.name, v.p_better, v.low, v.high, v.drawdown_ok, v.dsr, v.qualifies] for v in verdicts],
            ),
            f"The bars: probability at least {MIN_P_BETTER}, drawdown no larger than the incumbent's, "
            f"Deflated Sharpe at least {MIN_DSR}.",
            "## Sharpe by calendar year",
            markdown_table(["year", *returns.columns], yearly_rows(returns)),
        ]
    )


# --- The one-shot holdout of the chosen candidate -------------------------------------------------------
# Pre-registered before this code existed (docs/research/preregistration-portfolio-holdout.md).

CANDIDATE = "btc+eth-ensemble"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/portfolio-holdout.md")
POOLED_ALPHA_T = 2.0


class PortfolioHoldout(NamedTuple):
    """The holdout comparison of the candidate with a 50/50 buy and hold, and the pre-registered verdict."""

    days: int
    sharpe: float
    sharpe_bench: float
    max_dd: float
    max_dd_bench: float
    cagr: float
    cagr_bench: float
    alpha_t_holdout: float
    alpha_t_pooled: float
    positive_sharpe: bool
    drawdown_not_worse: bool
    pooled_significant: bool
    sharpe_incumbent: float
    max_dd_incumbent: float

    @property
    def confirmed(self) -> bool:
        """True only if all three pre-registered conditions hold."""
        return self.positive_sharpe and self.drawdown_not_worse and self.pooled_significant


def benchmark_returns(btc: pd.DataFrame, eth: pd.DataFrame, index: pd.Index) -> pd.Series:
    """A 50/50 BTC and ETH buy-and-hold portfolio, rebalanced daily, without costs."""
    return (held_returns(btc, index) + held_returns(eth, index)) / 2


def holdout_test(
    btc: pd.DataFrame, eth: pd.DataFrame, costs: Costs, start: pd.Timestamp = HOLDOUT_START
) -> PortfolioHoldout:
    """Run the candidate over all bars (so it has its history) and judge it from `start` on."""
    returns = candidate_returns(btc, eth, costs)
    bench = benchmark_returns(btc, eth, returns.index)
    inside = returns.index >= start
    mine, held, incumbent = returns[CANDIDATE][inside], bench[inside], returns[INCUMBENT][inside]
    pooled = alpha_t(returns[CANDIDATE], bench)
    return PortfolioHoldout(
        len(mine),
        annualized_sharpe(mine, PER_YEAR),
        annualized_sharpe(held, PER_YEAR),
        max_drawdown(mine),
        max_drawdown(held),
        cagr(mine),
        cagr(held),
        alpha_t(mine, held),
        pooled,
        annualized_sharpe(mine, PER_YEAR) > 0,
        max_drawdown(mine) <= max_drawdown(held),
        pooled >= POOLED_ALPHA_T,
        annualized_sharpe(incumbent, PER_YEAR),
        max_drawdown(incumbent),
    )


def holdout_text(result: PortfolioHoldout, costs_bps: float) -> str:
    """The report for one holdout run."""
    verdict = "**Confirmed**" if result.confirmed else "**Not confirmed**"
    rows = [
        ["Sharpe (annualised)", result.sharpe, result.sharpe_bench, result.sharpe_incumbent],
        ["max drawdown", result.max_dd, result.max_dd_bench, result.max_dd_incumbent],
        ["CAGR", result.cagr, result.cagr_bench, "-"],
    ]
    checks = [
        ("holdout Sharpe is positive", result.positive_sharpe),
        ("holdout drawdown is no worse than the 50/50 buy and hold's", result.drawdown_not_worse),
        (f"pooled alpha t against that benchmark is at least {POOLED_ALPHA_T:g}", result.pooled_significant),
    ]
    return "\n\n".join(
        [
            f"# One-shot holdout: {CANDIDATE}",
            f"Run once on {result.days} daily bars from {HOLDOUT_START:%Y-%m-%d}, "
            f"with {costs_bps:g} bps per side in costs. The candidate and the three conditions were fixed "
            "before the holdout was read (`docs/research/preregistration-portfolio-holdout.md`).",
            f"{verdict}: " + "; ".join(f"{name}: {'yes' if ok else 'no'}" for name, ok in checks) + ".",
            markdown_table(["measure", CANDIDATE, "50/50 buy and hold", "incumbent sma100+voltarget"], rows),
            f"Alpha t against the benchmark: holdout only {result.alpha_t_holdout:.2f}, "
            f"pooled over the whole history {result.alpha_t_pooled:.2f}. The incumbent column is a "
            "comparison, not a test: its own holdout was spent earlier. A holdout of this length can only "
            "detect a large difference, so it cannot say whether the candidate beats the incumbent.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the chosen candidate once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(
        CANDIDATE in line for line in records.read_text(encoding="utf-8").splitlines()
    ):
        raise LabError(f"the holdout was already run for {CANDIDATE}; see {RESULTS}")
    store = store_for(root, args)
    frames = [store.read(name) for name in (DAILY, ETH_DAILY)]
    for frame in frames:
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    result = holdout_test(frames[0], frames[1], Costs(args.fee_bps, args.slippage_bps))
    write_report(root / RESULTS, holdout_text(result, args.fee_bps + args.slippage_bps) + "\n")
    record = {"candidate": CANDIDATE, "ran_at": datetime.now(UTC).isoformat(), "confirmed": result.confirmed}
    records.parent.mkdir(parents=True, exist_ok=True)
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**record, **result._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.confirmed else EXIT_NOT_PASSED
