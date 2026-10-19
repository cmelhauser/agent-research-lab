"""Classical, low-parameter long/flat rules on Coinbase daily bars: the trial count is small on purpose.

The ICT agents tried hundreds of variants over two years, which no test can separate from luck. This study
instead pre-registers ten textbook rules (trend filters, time-series momentum, volatility targeting and
combinations), runs them over the whole pre-2025 history (9.4 years), and charges all ten to the Deflated
Sharpe. The holdout is untouched. The rules go long or flat only, because a US spot account cannot short.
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

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import (
    annualized_sharpe,
    deflated_sharpe,
    max_drawdown,
    probabilistic_sharpe,
    sharpe,
)
from lab.backtest.pbo import pbo_cscv
from lab.data.cli import store_for
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START, training
from lab.research.thresholds import alpha_t_stats

DAILY = "coinbase/candles/BTC-USD/86400"
PER_YEAR = 365.0
TARGET_VOL = 0.40  # annual volatility the sizing rule aims for
VOL_WINDOW = 30
DSR_CUT = 0.75  # calibrated in docs/research/acceptance-bar.md
TREND_WINDOWS = (50, 100, 200)
MOMENTUM_WINDOWS = (30, 90, 180)


class Rule(NamedTuple):
    """One pre-registered strategy."""

    name: str
    position: str  # human description


def sma_trend(close: pd.Series, window: int) -> pd.Series:
    """Long (1) when the close is above its trailing mean, otherwise flat (0)."""
    return (close > close.rolling(window).mean()).astype(float)


def momentum(close: pd.Series, window: int) -> pd.Series:
    """Long when the trailing return over `window` days is positive."""
    return (close / close.shift(window) - 1.0 > 0).astype(float)


def vol_target(close: pd.Series, target: float = TARGET_VOL) -> pd.Series:
    """Exposure that targets annual volatility `target`, capped at 1, from trailing realised volatility."""
    realised = np.log(close).diff().rolling(VOL_WINDOW).std() * math.sqrt(PER_YEAR)
    return (target / realised).clip(upper=1.0).fillna(0.0)


def rules(close: pd.Series) -> dict[str, pd.Series]:
    """Every pre-registered rule's target position (decided at each day's close)."""
    out = {f"sma{n}": sma_trend(close, n) for n in TREND_WINDOWS}
    out |= {f"mom{n}": momentum(close, n) for n in MOMENTUM_WINDOWS}
    out["voltarget"] = vol_target(close)
    out |= {f"sma{n}+voltarget": sma_trend(close, n) * vol_target(close) for n in TREND_WINDOWS}
    return out


class Row(NamedTuple):
    """Summary statistics of one strategy."""

    name: str
    sharpe_annual: float
    dsr: float
    max_drawdown: float
    cagr: float
    exposure: float
    trades: int
    alpha_t: float
    years_beating: str


def cagr(returns: pd.Series) -> float:
    """Compound annual growth rate of a daily return series."""
    growth = float((1.0 + returns.fillna(0.0)).prod())
    return growth ** (PER_YEAR / max(len(returns), 1)) - 1.0 if growth > 0 else -1.0


def years_beating(returns: pd.Series, benchmark: pd.Series) -> str:
    """Calendar years in which the strategy's Sharpe beats buy and hold's, as 'wins/years'."""
    by_year = returns.groupby(returns.index.year)
    bench_year = benchmark.groupby(benchmark.index.year)
    wins = sum(sharpe(by_year.get_group(y)) > sharpe(bench_year.get_group(y)) for y in by_year.groups)
    return f"{wins}/{len(by_year.groups)}"


def study(close_frame: pd.DataFrame, costs: Costs) -> tuple[list[Row], float, pd.DataFrame]:
    """Run every rule and buy and hold; returns rows (buy and hold last), PBO, and the returns matrix."""
    bars = close_frame.reset_index(drop=True)
    series = rules(bars["close"])
    results = {name: backtest(bars, pos, costs) for name, pos in series.items()}
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    matrix = pd.DataFrame({name: r.returns for name, r in results.items()})
    benchmark = held.returns
    variance = max(float(np.var([sharpe(matrix[c]) for c in matrix], ddof=1)), 1.0 / len(matrix))
    rows = [summarise(name, results[name], benchmark, len(results), variance) for name in matrix]
    rows.append(summarise("buy and hold", held, benchmark, 1, 0.0))
    pbo = pbo_cscv(matrix.to_numpy(), 16).pbo
    return rows, pbo, matrix


def summarise(name: str, result, benchmark: pd.Series, n_trials: int, variance: float) -> Row:
    """One strategy's row."""
    r = result.returns
    return Row(
        name,
        annualized_sharpe(r, PER_YEAR),
        deflated_sharpe(r, n_trials, variance) if n_trials > 1 else probabilistic_sharpe(r),
        max_drawdown(r),
        cagr(r),
        result.exposure,
        result.trades,
        float(alpha_t_stats(r.to_numpy()[None, :], benchmark.to_numpy())[0])
        if name != "buy and hold"
        else 0.0,
        years_beating(r, benchmark) if name != "buy and hold" else "-",
    )


def verdict_for(rows: list[Row]) -> str:
    """Which rules clear all three bars (Deflated Sharpe, Sharpe and drawdown against buy and hold)."""
    hold = rows[-1]
    keepers = [
        r.name
        for r in rows[:-1]
        if r.dsr >= DSR_CUT
        and r.sharpe_annual >= hold.sharpe_annual
        and r.max_drawdown <= hold.max_drawdown / 2
    ]
    if keepers:
        return "Rules that clear all three bars: " + ", ".join(keepers) + "."
    return "**No rule clears all three bars.**"


def classical_report(store: Store, args: argparse.Namespace) -> str:
    """Ten pre-registered rules over the full pre-holdout daily history, deflated for ten trials."""
    frame = training(store.read(DAILY))
    frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    rows, pbo, _ = study(frame.set_index(EVENT_TIME, drop=False), Costs(args.fee_bps, args.slippage_bps))
    first, last = frame[EVENT_TIME].min(), frame[EVENT_TIME].max()
    columns = [
        "rule",
        "Sharpe",
        "DSR",
        "max DD",
        "CAGR",
        "exposure",
        "trades",
        "alpha t",
        "years beating B&H",
    ]
    return "\n\n".join(
        [
            "# Classical long/flat rules on Coinbase daily BTC",
            "Generated by `lab research classical`. "
            f"{len(frame)} daily bars, {first:%Y-%m-%d} to {last:%Y-%m-%d} (before the 2025 holdout). "
            "Ten rules were fixed in advance in `lab/research/classical.py` and all ten count as trials. "
            "Decisions at each close, fills at the next open, "
            f"{args.fee_bps:g} bps fee plus {args.slippage_bps:g} bps slippage per side. "
            "The Deflated Sharpe uses 10 trials (buy and hold shows its plain PSR). "
            f"The three bars: Deflated Sharpe at least {DSR_CUT}, Sharpe at least buy and hold's, "
            "and drawdown at most half of buy and hold's.",
            verdict_for(rows),
            f"Probability of backtest overfitting across the ten rules: **{pbo:.2f}**.",
            markdown_table(columns, [list(r) for r in sorted(rows, key=lambda r: r.dsr, reverse=True)]),
        ]
    )


# --- The one-shot holdout test of the pre-selected rule -------------------------------------------------
# Pre-registered before the holdout was read (docs/research/preregistration-classical-holdout.md).

CANDIDATE = "sma100+voltarget"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/classical-holdout.md")
POOLED_ALPHA_T = 2.0


class Holdout(NamedTuple):
    """The holdout comparison of the candidate with buy and hold, and the pre-registered verdict."""

    days: int
    sharpe: float
    sharpe_hold: float
    max_dd: float
    max_dd_hold: float
    cagr: float
    cagr_hold: float
    alpha_t_holdout: float
    alpha_t_pooled: float
    positive_sharpe: bool
    drawdown_not_worse: bool
    pooled_significant: bool

    @property
    def confirmed(self) -> bool:
        """True only if all three pre-registered conditions hold."""
        return self.positive_sharpe and self.drawdown_not_worse and self.pooled_significant


def alpha_t(returns: pd.Series, benchmark: pd.Series) -> float:
    """Alpha t-statistic of `returns` against `benchmark`."""
    return float(alpha_t_stats(returns.to_numpy()[None, :], benchmark.to_numpy())[0])


def holdout_test(frame: pd.DataFrame, costs: Costs, start: pd.Timestamp = HOLDOUT_START) -> Holdout:
    """Run the candidate over all bars (so it has its history) and judge it from `start` on."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    mine = backtest(bars, rules(bars["close"])[CANDIDATE], costs).returns
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0)).returns
    inside = mine.index >= start
    mine_h, held_h = mine[inside], held[inside]
    pooled = alpha_t(mine, held)
    return Holdout(
        len(mine_h),
        annualized_sharpe(mine_h, PER_YEAR),
        annualized_sharpe(held_h, PER_YEAR),
        max_drawdown(mine_h),
        max_drawdown(held_h),
        cagr(mine_h),
        cagr(held_h),
        alpha_t(mine_h, held_h),
        pooled,
        annualized_sharpe(mine_h, PER_YEAR) > 0,
        max_drawdown(mine_h) <= max_drawdown(held_h),
        pooled >= POOLED_ALPHA_T,
    )


def holdout_text(result: Holdout, costs_bps: float) -> str:
    """The report for one holdout run."""
    verdict = "**Confirmed**" if result.confirmed else "**Not confirmed**"
    rows = [
        ["Sharpe (annualised)", result.sharpe, result.sharpe_hold],
        ["max drawdown", result.max_dd, result.max_dd_hold],
        ["CAGR", result.cagr, result.cagr_hold],
    ]
    checks = [
        ("holdout Sharpe is positive", result.positive_sharpe),
        ("holdout drawdown is no worse than buy and hold's", result.drawdown_not_worse),
        (f"pooled alpha t against buy and hold is at least {POOLED_ALPHA_T:g}", result.pooled_significant),
    ]
    return "\n\n".join(
        [
            f"# One-shot holdout: {CANDIDATE}",
            f"Run once on {result.days} daily bars from {HOLDOUT_START:%Y-%m-%d}, "
            f"with {costs_bps:g} bps per side in costs. The rule and the three conditions were fixed "
            "before the holdout was read (`docs/research/preregistration-classical-holdout.md`).",
            f"{verdict}: " + "; ".join(f"{name}: {'yes' if ok else 'no'}" for name, ok in checks) + ".",
            markdown_table(["measure", CANDIDATE, "buy and hold"], rows),
            f"Alpha t against buy and hold: holdout only {result.alpha_t_holdout:.2f}, "
            f"pooled over the whole history {result.alpha_t_pooled:.2f}. A holdout of this length can only "
            "detect a large difference, so a failed alpha test here is weak evidence either way.",
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the pre-selected rule once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(
        CANDIDATE in line for line in records.read_text(encoding="utf-8").splitlines()
    ):
        raise LabError(f"the holdout was already run for {CANDIDATE}; see {RESULTS}")
    costs = Costs(args.fee_bps, args.slippage_bps)
    frame = store_for(root, args).read(DAILY)
    frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    result = holdout_test(frame, costs)
    write_report(root / RESULTS, holdout_text(result, args.fee_bps + args.slippage_bps) + "\n")
    record = {"candidate": CANDIDATE, "ran_at": datetime.now(UTC).isoformat(), "confirmed": result.confirmed}
    records.parent.mkdir(parents=True, exist_ok=True)
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**record, **result._asdict()}, sort_keys=True) + "\n")
    return EXIT_OK if result.confirmed else EXIT_NOT_PASSED
