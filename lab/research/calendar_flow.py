"""Calendar and flow regularities on BTC and ETH hourly bars: 12 fixed schedules (trials 164 to 175).

Pre-registered in docs/research/preregistration-calendar-flow.md before any rule was run. Each rule is long
1.0 inside a clock-defined window and flat outside it, on Binance spot hourly bars before 2025, at 10 bps a
side; the family is judged by Romano-Wolf within the twelve, the Deflated Sharpe at the lab's trial count,
correlation with the daily candidate and survival at 20 bps a side.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown, sharpe
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import PER_YEAR
from lab.research.ict_revisit import SYMBOLS, coin_bars, daily_returns, deflated
from lab.research.multiple_testing import LEVEL, romano_wolf
from lab.research.portfolio import CANDIDATE, ensemble_rule, yearly_rows
from lab.research.report import markdown_table
from lab.research.stress import BASE_COSTS

START = pd.Timestamp("2018-01-01", tz="UTC")
FIRST_TRIAL, N_TRIALS = 164, 175
MIN_DSR, MAX_CORR = 0.75, 0.85
HIGH_COSTS, MAKER_COSTS = Costs(10.0, 10.0), Costs(1.0, 1.0)
SCHEDULES = ("weekend", "turn of month", "US session", "Asia session", "before funding", "after funding")
FUNDING_HOURS = (0, 8, 16)


class Rule(NamedTuple):
    """One pre-registered schedule on one coin."""

    name: str
    schedule: str
    coin: str


def rules() -> list[Rule]:
    """The twelve rules in trial order: the six schedules on BTC, then on ETH."""
    return [Rule(f"{coin} {s}", s, coin) for coin in SYMBOLS for s in SCHEDULES]


def in_window(stamps: pd.DatetimeIndex, schedule: str) -> np.ndarray:
    """True for the hours a schedule is long: the bar that starts at the stamp is held."""
    hour, weekday = np.asarray(stamps.hour), np.asarray(stamps.weekday)
    day = np.asarray(stamps.day)
    if schedule == "weekend":
        return weekday >= 5
    if schedule == "turn of month":
        days_left = np.asarray((stamps + pd.offsets.MonthEnd(0)).day) - day
        return (days_left <= 1) | (day == 1)
    if schedule == "US session":
        return (weekday < 5) & (hour >= 13) & (hour < 21)
    if schedule == "Asia session":
        return hour < 8
    offsets = (hour[:, None] - np.array(FUNDING_HOURS)[None, :]) % 24
    if schedule == "before funding":
        return (offsets >= 22).any(axis=1)
    return (offsets < 2).any(axis=1)


def position(bars: pd.DataFrame, schedule: str) -> pd.Series:
    """The position decided at each bar's close: long if the *next* bar's hour is inside the window."""
    stamps = pd.DatetimeIndex(pd.to_datetime(bars[EVENT_TIME], utc=True)) + pd.Timedelta(hours=1)
    return pd.Series(in_window(stamps, schedule).astype(float), index=bars.index)


def window(series: pd.Series) -> pd.Series:
    """The days of a daily series from the evaluation start."""
    return series[series.index >= START]


class Outcome(NamedTuple):
    """One rule's daily returns at three cost levels and its activity."""

    rule: Rule
    daily: pd.Series
    dear: pd.Series
    maker: pd.Series
    round_trips_per_year: float
    gross_daily: pd.Series


def run_rule(rule: Rule, bars: pd.DataFrame) -> Outcome:
    """Backtest a schedule at 10, 20 and 2 bps a side and with no costs, as daily returns from 2018."""
    pos = position(bars, rule.schedule)
    runs = [backtest(bars, pos, c) for c in (BASE_COSTS, HIGH_COSTS, MAKER_COSTS, Costs(0.0, 0.0))]
    dailies = [window(daily_returns(r.returns)) for r in runs]
    stamps = pd.DatetimeIndex(pd.to_datetime(bars[EVENT_TIME], utc=True))
    held = pos[(stamps >= START).tolist()]
    trips = float(held.diff().abs().sum() / 2.0) / (len(dailies[0]) / PER_YEAR)
    return Outcome(rule, dailies[0], dailies[1], dailies[2], trips, dailies[3])


def candidate_daily(store: Store) -> pd.Series:
    """The daily candidate (half BTC, half ETH, the averaged trend rule) on the same hourly source."""
    legs = []
    for coin in SYMBOLS:
        bars = coin_bars(store, coin, "1d")
        legs.append(daily_returns(backtest(bars, ensemble_rule(bars["close"]), BASE_COSTS).returns))
    return window((legs[0] + legs[1]) / 2)


class Row(NamedTuple):
    """The table row of one rule."""

    name: str
    sharpe: float
    drawdown: float
    p_adjusted: float
    dsr: float
    correlation: float
    sharpe_dear: float
    sharpe_maker: float
    round_trips: float
    break_even_bps: float
    joins: bool


def break_even(out: Outcome) -> float:
    """The cost per side, in bps, at which the schedule's mean daily return would be zero."""
    cost_paid = float((out.gross_daily - out.daily).mean())  # at 10 bps a side
    return float(out.gross_daily.mean() / cost_paid * 10.0) if cost_paid > 0 else float("nan")


def evaluate(store: Store) -> tuple[list[Row], pd.DataFrame]:
    """Every rule's row and the frame of daily returns (candidate first) for the yearly table."""
    bars = {coin: coin_bars(store, coin, "1h") for coin in SYMBOLS}
    outs = [run_rule(r, bars[r.coin]) for r in rules()]
    frame = pd.DataFrame({o.rule.name: o.daily for o in outs})
    base = candidate_daily(store).reindex(frame.index)
    adjusted = romano_wolf(frame)["p_adjusted"]
    variance = max(float(np.var([sharpe(o.daily) for o in outs], ddof=1)), 1.0 / len(frame))
    rows = []
    for o in outs:
        p, dsr = float(adjusted[o.rule.name]), deflated(o.daily, N_TRIALS, variance)
        corr = float(o.daily.corr(base))
        dear = annualized_sharpe(o.dear, PER_YEAR)
        joins = p < LEVEL and dsr >= MIN_DSR and corr <= MAX_CORR and dear > 0
        rows.append(
            Row(
                o.rule.name,
                annualized_sharpe(o.daily, PER_YEAR),
                max_drawdown(o.daily),
                p,
                dsr,
                corr,
                dear,
                annualized_sharpe(o.maker, PER_YEAR),
                o.round_trips_per_year,
                break_even(o),
                bool(joins),
            )
        )
    return rows, pd.concat([base.rename(CANDIDATE), frame], axis=1).dropna()


def calendar_flow_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    rows, frame = evaluate(store)
    winners = [r.name for r in rows if r.joins]
    verdict = (
        f"**{len(winners)} of {len(rows)} rules join:** {', '.join(winners)}."
        if winners
        else f"**None of the {len(rows)} rules joins.** No clock-defined schedule earns its costs."
    )
    headers = [
        "rule", "Sharpe (10 bps)", "max drawdown", "Romano-Wolf p", "Deflated Sharpe", "corr. with candidate",
        "Sharpe (20 bps)", "Sharpe (2 bps)", "round trips / year", "break-even bps a side", "joins",
    ]  # fmt: skip
    table = [[*r[:-1], "yes" if r.joins else "no"] for r in rows]
    return "\n\n".join(
        [
            f"# Calendar and flow regularities: 12 schedules (trials {FIRST_TRIAL} to {N_TRIALS})",
            "Generated by `lab research calendar-flow`. Pre-registered in "
            "`docs/research/preregistration-calendar-flow.md` before any rule was run. Binance spot hourly "
            f"bars, {len(frame)} days from {frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d}, "
            "long 1.0 inside each window, fills at the next hour's open, 5 bps fee plus 5 bps slippage a "
            "side, 2025+ unread.",
            verdict,
            markdown_table(headers, table),
            f"Bar: Romano-Wolf adjusted p below {LEVEL} within the twelve, Deflated Sharpe at least "
            f"{MIN_DSR} at {N_TRIALS} trials, correlation with `{CANDIDATE}` at most {MAX_CORR}, Sharpe "
            "above zero at 20 bps a side. The 2 bps column is a maker-rebate world the lab cannot trade; "
            "break-even is the cost per side at which the schedule's mean return is zero.",
            "## Sharpe by calendar year (the candidate first)",
            markdown_table(["year", *frame.columns], yearly_rows(frame)),
        ]
    )
