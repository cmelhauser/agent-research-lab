"""The ICT idea revisited with the audit's fixes: 30 held-position variants (trials 96 to 125).

Pre-registered in docs/research/preregistration-ict-revisit.md before any variant was run. Every variant is
a long-or-flat position run through the real engine at 5 bps fee plus 5 bps slippage a side, on BTC and ETH,
with the Deflated Sharpe computed on the daily returns of all 30 and an effective trial count from their
measured correlation. Only data known before 2025-01-01 is read.
"""

from __future__ import annotations

import argparse
from itertools import combinations
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, deflated_sharpe, max_drawdown, sharpe
from lab.data.store import EVENT_TIME, Store
from lab.features import ict
from lab.research.classical import DAILY, PER_YEAR, alpha_t
from lab.research.portfolio import CANDIDATE, ETH_DAILY, candidate_returns, ensemble_rule
from lab.research.report import markdown_table
from lab.research.split import training
from lab.research.stress import BASE_COSTS
from lab.research.timeframe import resample_bars

SYMBOLS = {"BTC": "BTCUSDT", "ETH": "ETHUSDT"}
SOURCE = "binance/spot/klines/{}/1h"
RESAMPLE = {"1h": None, "4h": "4h", "1d": "1D"}
HIGH_COSTS = Costs(10.0, 10.0)
TRIAL_COUNT = 30
FIRST_TRIAL = 96
MIN_DSR, MIN_DRAWDOWN_SHARE, MAX_CORRELATION = 0.75, 0.5, 0.85
WIDTHS = (8, 13)


class Variant(NamedTuple):
    """One pre-registered variant."""

    name: str
    group: str
    coin: str
    timeframe: str
    kind: str  # trend, range, discount, premium, reversal-trend, filter-up, filter-not-down, wide-N, killzone
    width: int = 2


class Outcome(NamedTuple):
    """A variant's results over the development window."""

    variant: Variant
    daily: pd.Series  # net daily return (the sum of its bars' returns in each UTC day)
    cheap_sharpe: float  # the same variant at 20 bps a side
    trades: int
    exposure: float


def variants() -> list[Variant]:
    """The 30 variants, in the pre-registered order."""
    out = []
    for coin in SYMBOLS:
        for tf in ("4h", "1d"):
            for kind in ("trend", "reversal-trend", "discount", "premium"):
                out.append(Variant(f"A {coin} {tf} {kind}", "A", coin, tf, kind))
    for coin in SYMBOLS:
        for kind in ("filter-up", "filter-not-down"):
            out.append(Variant(f"B {coin} 1d {kind}", "B", coin, "1d", kind))
    for coin in SYMBOLS:
        for tf in ("4h", "1d"):
            for width in WIDTHS:
                out.append(Variant(f"C {coin} {tf} trend width {width}", "C", coin, tf, "trend", width))
    for coin in SYMBOLS:
        out.append(Variant(f"D {coin} 1h killzone", "D", coin, "1h", "killzone"))
    return out


def coin_bars(store: Store, coin: str, timeframe: str) -> pd.DataFrame:
    """Binance spot bars of a coin at 1h, 4h or 1d, known before the holdout, sorted with a fresh index."""
    hourly = training(store.read(SOURCE.format(SYMBOLS[coin]))).sort_values(EVENT_TIME).reset_index(drop=True)
    rule = RESAMPLE[timeframe]
    bars = hourly if rule is None else resample_bars(hourly, rule, pd.Timedelta("1h"))
    return bars.sort_values(EVENT_TIME).reset_index(drop=True)


def position(bars: pd.DataFrame, v: Variant) -> pd.Series:
    """The variant's long-or-flat position, decided at each bar's close."""
    swing = ict.swings(bars, v.width, v.width)
    trend = ict.market_structure(bars, swing)["trend"]
    if v.kind == "trend":
        flag = trend == 1
    elif v.kind == "reversal-trend":
        flag = trend == -1
    elif v.kind in ("discount", "premium"):
        zones = ict.premium_discount(bars, swing)
        flag = zones["in_discount" if v.kind == "discount" else "in_premium"]
    elif v.kind == "killzone":
        zones = ict.killzones(bars)
        flag = (trend == 1) & zones[list(ict.KILLZONES)].any(axis=1)
    else:  # the higher-timeframe filter on the averaged-trend rule
        up = (trend == 1) if v.kind == "filter-up" else (trend != -1)
        return ensemble_rule(bars["close"]) * up.astype(float)
    return flag.astype(float)


def daily_returns(returns: pd.Series) -> pd.Series:
    """Bar returns summed into UTC days."""
    return returns.groupby(returns.index.floor("D")).sum()


def run(store: Store, v: Variant, costs: Costs) -> tuple[pd.Series, int, float]:
    """The variant's bar returns, material trades and exposure at `costs`."""
    bars = coin_bars(store, v.coin, v.timeframe)
    result = backtest(bars, position(bars, v), costs)
    return result.returns, result.trades, result.exposure


def outcome(store: Store, v: Variant) -> Outcome:
    """One variant at the base cost and its Sharpe at double the cost."""
    returns, trades, exposure = run(store, v, BASE_COSTS)
    cheap, _, _ = run(store, v, HIGH_COSTS)
    return Outcome(
        v, daily_returns(returns), annualized_sharpe(daily_returns(cheap), PER_YEAR), trades, exposure
    )


def benchmark(store: Store, coin: str) -> pd.Series:
    """Buy and hold of the coin as daily returns (no costs)."""
    bars = coin_bars(store, coin, "1d")
    return daily_returns(backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0)).returns)


def mean_correlation(series: list[pd.Series]) -> float:
    """The mean pairwise correlation of the variants' daily returns, on each pair's common days."""
    values = [s.corr(t) for s, t in combinations(series, 2) if len(s.index.intersection(t.index)) > 30]
    return float(np.nanmean(values))


def effective_count(n: int, rho: float) -> float:
    """Independent-equivalent trials for `n` trials with mean correlation `rho`: rho + (1 - rho) * n."""
    return rho + (1.0 - rho) * n


def deflated(daily: pd.Series, n_eff: float, trial_variance: float) -> float:
    """The Deflated Sharpe of a daily series against `n_eff` trials."""
    return deflated_sharpe(daily, max(round(n_eff), 1), trial_variance)


class Row(NamedTuple):
    """The table row of one variant."""

    name: str
    sharpe: float
    drawdown: float
    alpha_t: float
    correlation: float
    dsr: float
    trades: int
    exposure: float
    cheap_sharpe: float
    dsr_floor: float  # descriptive only: the same Deflated Sharpe with the trial variance at its 1/T floor
    joins: bool


def joins(out: Outcome, held: pd.Series, candidate: pd.Series, dsr: float, base: float | None) -> bool:
    """The pre-registered bar: DSR, Sharpe and drawdown against buy and hold, correlation, group B's base."""
    mine = out.daily
    sh = annualized_sharpe(mine, PER_YEAR)
    ok = (
        dsr >= MIN_DSR
        and sh >= annualized_sharpe(held, PER_YEAR)
        and max_drawdown(mine) <= MIN_DRAWDOWN_SHARE * max_drawdown(held)
        and abs(mine.corr(candidate)) <= MAX_CORRELATION
    )
    return bool(ok and (base is None or sh > base))


class Trials(NamedTuple):
    """The 30 outcomes with their mean correlation, effective count, trial variance and its floor."""

    outcomes: list[Outcome]
    rho: float
    n_eff: float
    variance: float
    floor: float


def run_all(store: Store) -> Trials:
    """Run every variant and measure how correlated, and how dispersed in Sharpe, the trials are."""
    outs = [outcome(store, v) for v in variants()]
    rho = mean_correlation([o.daily for o in outs])
    floor = 1.0 / float(np.mean([len(o.daily) for o in outs]))
    variance = max(float(np.var([sharpe(o.daily) for o in outs], ddof=1)), floor)
    return Trials(outs, rho, effective_count(len(outs), rho), variance, floor)


def candidate_daily(store: Store) -> pd.Series:
    """The swarm's candidate `btc+eth-ensemble` as daily returns on UTC days, before 2025."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    candidate = candidate_returns(training(btc), training(eth))[CANDIDATE]
    candidate.index = candidate.index.floor("D")
    return candidate


def row_of(out: Outcome, trials: Trials, candidate: pd.Series, held: pd.Series, base: float | None) -> Row:
    """The table row of one outcome against buy and hold, the candidate and (group B) the unfiltered rule."""
    mine = out.daily
    dsr = deflated(mine, trials.n_eff, trials.variance)
    common = mine.index.intersection(held.index)
    return Row(
        out.variant.name,
        annualized_sharpe(mine, PER_YEAR),
        max_drawdown(mine),
        alpha_t(mine.loc[common], held.loc[common]),
        float(mine.corr(candidate)),
        dsr,
        out.trades,
        out.exposure,
        out.cheap_sharpe,
        deflated(mine, trials.n_eff, trials.floor),
        joins(out, held, candidate, dsr, base),
    )


def evaluate(store: Store) -> tuple[list[Row], float, float, dict[str, float]]:
    """Every variant's row, the mean correlation, the effective trial count and the unfiltered Sharpes."""
    trials, candidate = run_all(store), candidate_daily(store)
    held = {coin: benchmark(store, coin) for coin in SYMBOLS}
    base = {coin: annualized_sharpe(unfiltered(store, coin), PER_YEAR) for coin in SYMBOLS}
    rows = [
        row_of(
            o,
            trials,
            candidate,
            held[o.variant.coin],
            base[o.variant.coin] if o.variant.group == "B" else None,
        )
        for o in trials.outcomes
    ]
    return rows, trials.rho, trials.n_eff, base


def unfiltered(store: Store, coin: str) -> pd.Series:
    """The averaged-trend-times-volatility-target rule on the coin's daily Binance bars, no ICT filter."""
    bars = coin_bars(store, coin, "1d")
    return daily_returns(backtest(bars, ensemble_rule(bars["close"]), BASE_COSTS).returns)


def ict_revisit_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    rows, rho, n_eff, base = evaluate(store)
    winners = [r.name for r in rows if r.joins]
    verdict = (
        f"**{len(winners)} of {len(rows)} variants join:** {', '.join(winners)}."
        if winners
        else f"**None of the {len(rows)} variants joins.** The held-position forms of these ICT ideas do "
        "not clear the pre-registered bar after costs."
    )
    table = [
        [
            r.name,
            r.sharpe,
            r.drawdown,
            r.alpha_t,
            r.correlation,
            r.dsr,
            r.dsr_floor,
            r.trades,
            r.exposure,
            r.cheap_sharpe,
            "yes" if r.joins else "no",
        ]
        for r in rows
    ]
    headers = [
        "variant",
        "Sharpe",
        "max drawdown",
        "alpha t vs buy and hold",
        "corr with candidate",
        "Deflated Sharpe (the bar)",
        "Deflated Sharpe, floor variance (descriptive)",
        "trades",
        "exposure",
        "Sharpe at 20 bps",
        "joins",
    ]
    return "\n\n".join(
        [
            f"# The ICT idea revisited: 30 held-position variants (trials {FIRST_TRIAL} to "
            f"{FIRST_TRIAL + TRIAL_COUNT - 1})",
            "Generated by `lab research ict-revisit`. Pre-registered in "
            "`docs/research/preregistration-ict-revisit.md` before any variant was run. Held positions "
            "through the real engine, 10 bps a side, BTC and ETH, data before 2025-01-01 only.",
            verdict,
            f"Mean pairwise correlation of the 30 daily return series: {rho:.3f}; effective trial count "
            f"{n_eff:.1f} (plain count {TRIAL_COUNT}). The unfiltered averaged-trend rule on the same daily "
            f"Binance bars has a Sharpe of {base['BTC']:.2f} on BTC and {base['ETH']:.2f} on ETH "
            "(the baseline for group B).",
            markdown_table(headers, table),
            "Bar: Deflated Sharpe at least 0.75, Sharpe at least buy and hold's, drawdown at most half "
            "of buy and hold's, correlation with `btc+eth-ensemble` at most 0.85, and for group B a Sharpe "
            "above the unfiltered rule's. The trial variance is the 30 variants' own Sharpe variance, which "
            "the killzone variants (Sharpe near -5) inflate; the descriptive column uses the 1/T floor "
            "instead and is not part of the decision.",
        ]
    )
