"""Perpetual-market data as filters on the trend rule: 18 variants (trials 127 to 144).

Pre-registered in docs/research/preregistration-derivs-filters.md before any filter was run. Each variant
is the unfiltered averaged-trend-times-volatility-target rule on a coin's daily bars, taken flat on days when
a lagged derivative feature's 90-day z-score is beyond 2. Evaluation window 2020-10-01 to 2024-12-31; data
before the holdout only.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown, sharpe
from lab.data.store import EVENT_TIME, Store
from lab.features.scoring import rolling_z
from lab.research.classical import PER_YEAR
from lab.research.ict_revisit import (
    SYMBOLS,
    coin_bars,
    daily_returns,
    deflated,
    effective_count,
    mean_correlation,
)
from lab.research.portfolio import ensemble_rule
from lab.research.report import markdown_table
from lab.research.split import training
from lab.research.stress import BASE_COSTS, bootstrap

START = pd.Timestamp("2020-10-01", tz="UTC")
FUNDING = "binance/um/funding/{}"
PERP = "binance/um/klines/{}/1h"
METRICS = "binance/um/metrics/BTCUSDT"
Z_WINDOW, Z_MIN, Z_CUT = 90, 60, 2.0
FIRST_TRIAL, MIN_GAIN, MIN_P_BETTER, MIN_DSR, MAX_FLAGGED = 127, 0.10, 0.80, 0.75, 0.40
HIGH_COSTS = Costs(10.0, 10.0)


class Variant(NamedTuple):
    """One pre-registered filter."""

    name: str
    feature: str  # funding, basis, oi, longs, taker
    side: int  # +1: flat when the z-score is above the cut; -1: flat when below minus the cut
    horizon: str  # daily or weekly
    coin: str


def variants() -> list[Variant]:
    """The 18 variants in the pre-registered order."""
    plan = (
        ("funding hot", "funding", 1, ("BTC", "ETH")),
        ("funding cold", "funding", -1, ("BTC", "ETH")),
        ("basis hot", "basis", 1, ("BTC", "ETH")),
        ("open-interest surge", "oi", 1, ("BTC",)),
        ("longs crowded", "longs", 1, ("BTC",)),
        ("taker selling", "taker", -1, ("BTC",)),
    )
    return [
        Variant(f"{coin} {label} ({horizon})", feature, side, horizon, coin)
        for label, feature, side, coins in plan
        for coin in coins
        for horizon in ("daily", "weekly")
    ]


def day_of(frame: pd.DataFrame) -> pd.Series:
    """The UTC day of each row's event time."""
    return pd.to_datetime(frame[EVENT_TIME], utc=True).dt.floor("D")


def raw_daily(store: Store, coin: str, cut=training) -> pd.DataFrame:
    """Per UTC day: funding, basis and (BTC only) open interest, long/short ratio and taker ratio."""
    symbol = SYMBOLS[coin]
    funding = cut(store.read(FUNDING.format(symbol)))
    perp = cut(store.read(PERP.format(symbol))).sort_values(EVENT_TIME)
    spot = coin_bars(store, coin, "1d", cut)
    spot_close = spot.set_index(day_of(spot))["close"]
    perp_close = perp.groupby(day_of(perp))["close"].last()
    out = pd.DataFrame(
        {
            "funding": funding.groupby(day_of(funding))["funding_rate"].sum(),
            "basis": perp_close.reindex(spot_close.index) / spot_close - 1.0,
        }
    )
    if coin == "BTC":
        raw = cut(store.read(METRICS))
        valid = raw[(raw["open_interest"] > 0) & (raw["taker_buy_sell_ratio"] > 0)].sort_values(EVENT_TIME)
        last = valid.groupby(day_of(valid)).last()
        out["oi"] = last["open_interest"]
        out["longs"] = last["account_long_short_ratio"]
        out["taker"] = last["taker_buy_sell_ratio"]
    return out.sort_index()


def feature(raw: pd.DataFrame, v: Variant) -> pd.Series:
    """The variant's feature: the day's value, or its 7-day version (for open interest the 7-day change)."""
    series = raw[v.feature]
    if v.feature == "oi":
        series = series.pct_change(1 if v.horizon == "daily" else 7)
    elif v.horizon == "weekly":
        series = series.rolling(7).mean()
    return series


def flag(raw: pd.DataFrame, v: Variant) -> pd.Series:
    """True on the days the filter takes the rule flat: the lagged z-score beyond the cut."""
    z = rolling_z(feature(raw, v), Z_WINDOW, Z_MIN).shift(1)
    return (z > Z_CUT) if v.side > 0 else (z < -Z_CUT)


class Outcome(NamedTuple):
    """A variant's daily returns and what it removed, over the evaluation window."""

    variant: Variant
    daily: pd.Series
    cheap_daily: pd.Series
    flagged: pd.Series  # the base rule's daily returns on the flagged days


def window(series: pd.Series, start: pd.Timestamp = START) -> pd.Series:
    """The days of a daily series from `start` on."""
    return series[series.index >= start]


def run_variant(
    v: Variant, raw: pd.DataFrame, bars: pd.DataFrame, start: pd.Timestamp = START, flagger=flag
) -> tuple[Outcome, pd.Series]:
    """The filtered rule at 10 and 20 bps a side, and the unfiltered base at 10 bps (daily returns)."""
    base_position = ensemble_rule(bars["close"])
    days = pd.to_datetime(bars[EVENT_TIME], utc=True).dt.floor("D")
    off = flagger(raw, v).reindex(days).fillna(False).to_numpy()
    filtered = base_position * pd.Series(~off, index=bars.index).astype(float)
    mine = window(daily_returns(backtest(bars, filtered, BASE_COSTS).returns), start)
    cheap = window(daily_returns(backtest(bars, filtered, HIGH_COSTS).returns), start)
    base = window(daily_returns(backtest(bars, base_position, BASE_COSTS).returns), start)
    on_day = pd.Series(off, index=days.to_numpy()).groupby(level=0).any()
    removed = base[on_day.reindex(base.index, fill_value=False).to_numpy()]
    return Outcome(v, mine, cheap, removed), base


class Row(NamedTuple):
    """The table row of one variant."""

    name: str
    sharpe: float
    base_sharpe: float
    drawdown: float
    base_drawdown: float
    p_better: float
    dsr: float
    flagged_share: float
    removed_mean: float
    cheap_sharpe: float
    joins: bool


def evaluate(store: Store) -> tuple[list[Row], float, float]:
    """Every variant's row, the mean correlation and the effective trial count."""
    outs, bases = [], {}
    raws = {coin: raw_daily(store, coin) for coin in SYMBOLS}
    bars_of = {coin: coin_bars(store, coin, "1d") for coin in SYMBOLS}
    for v in variants():
        out, base = run_variant(v, raws[v.coin], bars_of[v.coin])
        outs.append(out)
        bases[v.name] = base
    rho = mean_correlation([o.daily for o in outs])
    n_eff = effective_count(len(outs), rho)
    floor = 1.0 / float(np.mean([len(o.daily) for o in outs]))
    variance = max(float(np.var([sharpe(o.daily) for o in outs], ddof=1)), floor)
    return [row_of(o, bases[o.variant.name], n_eff, variance) for o in outs], rho, n_eff


def row_of(out: Outcome, base: pd.Series, n_eff: float, variance: float) -> Row:
    """One variant against its own base under the pre-registered bar."""
    mine = out.daily
    common = mine.index.intersection(base.index)
    mine, base = mine.loc[common], base.loc[common]
    gain = annualized_sharpe(mine, PER_YEAR) - annualized_sharpe(base, PER_YEAR)
    p_better = bootstrap(mine.to_numpy(), base.to_numpy()).p_better_sharpe
    dsr = deflated(mine, n_eff, variance)
    share = float(len(out.flagged) / len(base))
    ok = (
        gain >= MIN_GAIN
        and max_drawdown(mine) <= max_drawdown(base)
        and p_better >= MIN_P_BETTER
        and dsr >= MIN_DSR
        and share <= MAX_FLAGGED
    )
    return Row(
        out.variant.name,
        annualized_sharpe(mine, PER_YEAR),
        annualized_sharpe(base, PER_YEAR),
        max_drawdown(mine),
        max_drawdown(base),
        p_better,
        dsr,
        share,
        float(out.flagged.mean() * PER_YEAR) if len(out.flagged) else 0.0,
        annualized_sharpe(out.cheap_daily, PER_YEAR),
        bool(ok),
    )


def derivs_filters_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    rows, rho, n_eff = evaluate(store)
    winners = [r.name for r in rows if r.joins]
    verdict = (
        f"**{len(winners)} of {len(rows)} filters join:** {', '.join(winners)}."
        if winners
        else f"**None of the {len(rows)} filters joins.** No perpetual-market flag improved the trend rule "
        "by the pre-registered margin."
    )
    table = [
        [
            r.name,
            r.sharpe,
            r.base_sharpe,
            r.drawdown,
            r.base_drawdown,
            r.p_better,
            r.dsr,
            r.flagged_share,
            r.removed_mean,
            r.cheap_sharpe,
            "yes" if r.joins else "no",
        ]
        for r in rows
    ]
    headers = [
        "filter",
        "Sharpe",
        "base Sharpe",
        "max drawdown",
        "base drawdown",
        "P(Sharpe higher)",
        "Deflated Sharpe",
        "share of days flagged",
        "base return removed (annualised)",
        "Sharpe at 20 bps",
        "joins",
    ]
    return "\n\n".join(
        [
            "# Perpetual-market filters on the trend rule: 18 variants "
            f"(trials {FIRST_TRIAL} to {FIRST_TRIAL + 17})",
            "Generated by `lab research derivs-filters`. Pre-registered in "
            "`docs/research/preregistration-derivs-filters.md` before any filter was run. Daily bars, "
            "2020-10-01 to 2024-12-31, 10 bps a side, features lagged one extra day, 2025+ unread.",
            verdict,
            f"Mean pairwise correlation of the 18 daily return series: {rho:.3f}; effective trial count "
            f"{n_eff:.1f} (plain count 18).",
            markdown_table(headers, table),
            "Bar: Sharpe at least the base's plus 0.10, drawdown no larger, P(Sharpe higher) at least 0.80, "
            "Deflated Sharpe at least 0.75, flagged on at most 40% of days. 'Base return removed' is the "
            "annualised mean return of the unfiltered rule on the days the flag took it flat: a positive "
            "number means the filter removed good days.",
        ]
    )
