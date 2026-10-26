"""A trend sleeve on index and commodity CFD proxies for the prop lane (trial 95).

Pre-registered in docs/research/preregistration-cfd-sleeve.md (with Amendment 1) before any number was
computed. One rule, the lab's averaged-trend rule unchanged, on SPY, GLD, SLV and USO (stand-ins for the
S&P 500, gold, silver and crude oil CFDs a prop firm lists), long or flat, decided at a close and filled at
the next close. Costs are a grid: 5 bps a side and an overnight swap of 0, 1.4 and 5 bps a night. Only data
before 2025-01-01 is read. Whether the sleeve joins the prop lane's candidates is the four-condition rule
in the pre-registration, evaluated at the base-case swap.
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.diversifiers import DATASET
from lab.research.portfolio import ensemble_rule
from lab.research.prop import BOTH, Paths, decision_family, score_rules, summarise
from lab.research.report import markdown_table
from lab.research.split import training
from lab.research.swarm_long import SIZES, START_SHORT, build_rows

INSTRUMENTS = {"S&P 500": "SPY", "gold": "GLD", "silver": "SLV", "crude oil": "USO"}
BREAKOUT = ("S&P 500", "silver", "crude oil")  # Breakout lists no gold; HyroTrader lists none of the four
PER_SIDE = 0.0005  # 5 bps commission plus spread on each change of position
SWAPS = (0.0, 1.4, 5.0)  # bps of notional per calendar night; 1.4 is about 5% a year
BASE_SWAP = 1.4
SHARE = 0.25  # the sleeve's share of the mix with the crypto swarm
TRADING_YEAR = 252
WARMUP_BARS = 203  # the 200-day average, two bars of delay and one to difference
BLOCK, RESAMPLES, SEED = 20, 2000, 20261022
CORRELATION_LIMIT = 0.30
WINDOW_END = pd.Timestamp("2024-12-31", tz="UTC")
TRIAL = 95


class Sleeve(NamedTuple):
    """The sleeve's net daily return, its worst-of-day return and the fraction of capital held, per day."""

    returns: pd.Series
    worst: pd.Series
    held: pd.Series


class Evidence(NamedTuple):
    """Everything the four conditions use, at one swap."""

    swap: float
    sharpe: float
    bootstrap_low: float
    correlation: float
    swarm_sharpe: float
    mix_sharpe: float
    swarm_drawdown: float
    mix_drawdown: float
    prop: list[tuple[float, float, float, float, float]]  # size, swarm pass, mix pass, swarm stuck, mix stuck

    @property
    def standalone(self) -> bool:
        """Condition 1: a positive Sharpe whose bootstrap 5th percentile is above zero."""
        return self.sharpe > 0 and self.bootstrap_low > 0

    @property
    def diversifying(self) -> bool:
        """Condition 2: a correlation with the crypto swarm within the limit either way."""
        return abs(self.correlation) <= CORRELATION_LIMIT

    @property
    def marginal_returns(self) -> bool:
        """Condition 3: the 75/25 mix has no lower Sharpe and no larger drawdown than the swarm alone."""
        return self.mix_sharpe >= self.swarm_sharpe and self.mix_drawdown <= self.swarm_drawdown

    @property
    def marginal_prop(self) -> bool:
        """Condition 4: at every size the mix passes no less often and is stuck no more often."""
        return all(
            mix_pass >= pass_ and mix_stuck <= stuck for _, pass_, mix_pass, stuck, mix_stuck in self.prop
        )

    @property
    def joins(self) -> bool:
        """All four conditions."""
        return self.standalone and self.diversifying and self.marginal_returns and self.marginal_prop


def load_bars(store: Store) -> dict[str, pd.DataFrame]:
    """Each instrument's close and low by day, from stored Yahoo bars known before the holdout."""
    out = {}
    for name, ticker in INSTRUMENTS.items():
        frame = training(store.read(DATASET.format(ticker))).sort_values(EVENT_TIME)
        out[name] = frame.set_index(pd.DatetimeIndex(frame[EVENT_TIME]))[["close", "low"]].astype(float)
    return out


def build_sleeve(
    bars: dict[str, pd.DataFrame], weights: dict[str, float], swap_bps: float, per_side: float = PER_SIDE
) -> Sleeve:
    """The sleeve on the days every listed instrument traded: positions from rule outputs two bars earlier."""
    close = pd.DataFrame({n: bars[n]["close"] for n in weights}).dropna()
    low = pd.DataFrame({n: bars[n]["low"] for n in weights}).reindex(close.index)
    weight = pd.Series(weights)
    change = close / close.shift(1) - 1.0
    position = pd.DataFrame({n: ensemble_rule(close[n]) for n in close}).shift(2).fillna(0.0)
    held = (position * weight).sum(axis=1)
    nights = close.index.to_series().diff().dt.days.fillna(1.0)
    cost = (position.diff().abs().fillna(0.0) * weight).sum(
        axis=1
    ) * per_side + held * nights * swap_bps * 1e-4
    low_move = np.minimum(low / close.shift(1) - 1.0, change)
    returns = (position * change * weight).sum(axis=1) - cost
    worst = (position * low_move * weight).sum(axis=1) - cost
    return Sleeve(returns.iloc[1:], worst.iloc[1:], held.iloc[1:])


def paths_on(sleeve: Sleeve, index: pd.Index, per_side: float = PER_SIDE) -> Paths:
    """The sleeve on the crypto swarm's calendar days: zero on days its markets were closed."""
    daily = sleeve.returns.reindex(index).fillna(0.0).to_numpy()
    worst = np.minimum(sleeve.worst.reindex(index).fillna(0.0).to_numpy(), daily)
    return Paths.from_daily(daily, worst=worst, per_side=per_side)


def mix(swarm: Paths, sleeve: Paths, share: float = SHARE) -> Paths:
    """`1 - share` of the swarm's paths plus `share` of the sleeve's, day by day."""
    keep = 1.0 - share
    return Paths(
        swarm.daily * keep + sleeve.daily * share,
        swarm.closes * keep + sleeve.closes * share,
        swarm.lows * keep + sleeve.lows * share,
        swarm.funding * keep + sleeve.funding * share,
        swarm.per_side,
    )


def sharpe_of(returns: pd.Series) -> float:
    """Annualised Sharpe on trading days."""
    return annualized_sharpe(returns, TRADING_YEAR)


def bootstrap_low(returns: pd.Series) -> float:
    """The 5th percentile of the Sharpe over 20-day block resamples (2,000, fixed seed)."""
    values = returns.to_numpy()
    n = len(values)
    rng = np.random.default_rng(SEED)
    starts = rng.integers(0, n - BLOCK + 1, size=(RESAMPLES, math.ceil(n / BLOCK)))
    sample = values[(starts[:, :, None] + np.arange(BLOCK)).reshape(RESAMPLES, -1)[:, :n]]
    spread = sample.std(axis=1)
    sharpes = np.where(spread > 0, sample.mean(axis=1) / np.where(spread > 0, spread, 1.0), 0.0)
    return float(np.percentile(sharpes * math.sqrt(TRADING_YEAR), 5))


def prop_rows(swarm: Paths, sleeve: Paths) -> list[tuple[float, float, float, float, float]]:
    """Weak-quartile pass and stuck share of the swarm alone and of the mix, at each size."""
    both = mix(swarm, sleeve)

    def summary(paths: Paths, size: float):
        """The weak-quartile summary of `paths` at `size` across the decision rule family."""
        scores = [s for s in (score_rules(paths.scaled(size), r, BOTH) for r in decision_family()) if s]
        return summarise("x", size, scores)

    out = []
    for size in SIZES:
        alone, combined = summary(swarm, size), summary(both, size)
        out.append((size, alone.weak_pass, combined.weak_pass, alone.weak_stuck, combined.weak_stuck))
    return out


def evidence(bars: dict[str, pd.DataFrame], swarm_row, swap: float) -> Evidence:
    """The figures behind the four conditions at one swap."""
    sleeve = build_sleeve(bars, dict.fromkeys(INSTRUMENTS, 0.25), swap)
    standalone = sleeve.returns.iloc[WARMUP_BARS:]
    standalone = standalone[standalone.index <= WINDOW_END]
    window = sleeve.returns[(sleeve.returns.index >= START_SHORT) & (sleeve.returns.index <= WINDOW_END)]
    swarm = swarm_row.returns[swarm_row.returns.index <= WINDOW_END]
    common = window.index.intersection(swarm.index)
    correlation = float(window.loc[common].corr(swarm.loc[common]))
    on_calendar = paths_on(sleeve, swarm_row.returns.index)
    combined = pd.Series(mix(swarm_row.paths, on_calendar).daily, index=swarm_row.returns.index)
    combined, alone = combined[combined.index <= WINDOW_END], swarm
    return Evidence(
        swap,
        sharpe_of(standalone),
        bootstrap_low(standalone),
        correlation,
        annualized_sharpe(alone, 365),
        annualized_sharpe(combined, 365),
        max_drawdown(alone),
        max_drawdown(combined),
        prop_rows(swarm_row.paths, on_calendar),
    )


def worst_20_day(returns: pd.Series) -> float:
    """The worst compounded return over any 20 consecutive days."""
    return float(((1.0 + returns).rolling(BLOCK).apply(np.prod, raw=True) - 1.0).min())


def by_instrument(bars: dict[str, pd.DataFrame]) -> list[list[object]]:
    """Each instrument alone at the base swap, from the first day all four have a rule output."""
    start = build_sleeve(bars, dict.fromkeys(INSTRUMENTS, 0.25), BASE_SWAP).returns.index[WARMUP_BARS]
    rows = []
    for name in INSTRUMENTS:
        r = build_sleeve(bars, {name: 1.0}, BASE_SWAP).returns
        r = r[(r.index >= start) & (r.index <= WINDOW_END)]
        rows.append([name, sharpe_of(r), max_drawdown(r), float((r != 0).mean())])
    return rows


def by_firm(bars: dict[str, pd.DataFrame]) -> list[list[object]]:
    """The sleeve restricted to what each surveyed firm lists (descriptive)."""
    start = build_sleeve(bars, dict.fromkeys(INSTRUMENTS, 0.25), BASE_SWAP).returns.index[WARMUP_BARS]
    rows = [["HyroTrader", "no index or commodity listed", "", ""]]
    for label, names in (("Breakout", BREAKOUT), ("the other five surveyed firms", tuple(INSTRUMENTS))):
        r = build_sleeve(bars, dict.fromkeys(names, 1.0 / len(names)), BASE_SWAP).returns
        r = r[(r.index >= start) & (r.index <= WINDOW_END)]
        rows.append([label, ", ".join(names), sharpe_of(r), max_drawdown(r)])
    return rows


def by_year(bars: dict[str, pd.DataFrame], swarm_row) -> list[list[object]]:
    """Calendar year: the sleeve's return, the swarm's, and their correlation (base swap)."""
    sleeve = build_sleeve(bars, dict.fromkeys(INSTRUMENTS, 0.25), BASE_SWAP).returns
    swarm = swarm_row.returns[swarm_row.returns.index <= WINDOW_END]
    rows = []
    for year in sorted({d.year for d in swarm.index}):
        s, w = sleeve[sleeve.index.year == year], swarm[swarm.index.year == year]
        common = s.index.intersection(w.index)
        rows.append(
            [
                year,
                float((1.0 + s).prod() - 1.0),
                float((1.0 + w).prod() - 1.0),
                float(s.loc[common].corr(w.loc[common])),
            ]
        )
    return rows


def flags(found: Evidence) -> list[object]:
    """The four conditions as words."""
    return [
        "yes" if ok else "no"
        for ok in (found.standalone, found.diversifying, found.marginal_returns, found.marginal_prop)
    ]


def cfd_sleeve_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    bars = load_bars(store)
    row = build_rows(store)[0]
    found = [evidence(bars, row, swap) for swap in SWAPS]
    base = next(e for e in found if e.swap == BASE_SWAP)
    risky = found[-1]
    sleeve = build_sleeve(bars, dict.fromkeys(INSTRUMENTS, 0.25), BASE_SWAP)
    on_calendar = paths_on(sleeve, row.returns.index)
    combined = pd.Series(mix(row.paths, on_calendar).daily, index=row.returns.index)
    verdict = (
        "**The sleeve passes all four conditions at the base-case swap.** "
        + (
            "It also passes at 5 bps a night."
            if risky.joins
            else "It does **not** pass at 5 bps a night, so it is firm-specific: usable only where the swap "
            "is low."
        )
        if base.joins
        else "**The sleeve does not pass all four conditions at the base-case swap**, so it does not join "
        "the prop lane's candidates."
    )
    return "\n\n".join(
        [
            "# CFD-proxy trend sleeve for the prop lane",
            "Generated by `lab research cfd-sleeve`. Pre-registered in "
            "`docs/research/preregistration-cfd-sleeve.md` (with Amendment 1) before any number was "
            f"computed; trial {TRIAL}. One rule, the lab's averaged-trend rule unchanged, on SPY, GLD, SLV "
            "and USO as stand-ins for the S&P 500, gold, silver and crude oil CFDs. Costs 5 bps a side plus "
            "an overnight swap. Data before 2025-01-01 only.",
            verdict,
            "## The four conditions, by swap (bps of notional per calendar night)",
            markdown_table(
                [
                    "swap",
                    "1 standalone Sharpe > 0 and bootstrap 5th pct > 0",
                    "2 |correlation| <= 0.30",
                    "3 mix keeps Sharpe, no deeper drawdown",
                    "4 prop weak-quartile pass no lower, stuck no higher at 0.5/0.75/1.0",
                ],
                [[e.swap, *flags(e)] for e in found],
            ),
            "## The figures",
            markdown_table(
                [
                    "swap",
                    "sleeve Sharpe (2007-2024)",
                    "bootstrap 5th pct",
                    "correlation with swarm",
                    "swarm Sharpe",
                    "mix Sharpe",
                    "swarm max DD",
                    "mix max DD",
                ],
                [
                    [
                        e.swap,
                        e.sharpe,
                        e.bootstrap_low,
                        e.correlation,
                        e.swarm_sharpe,
                        e.mix_sharpe,
                        e.swarm_drawdown,
                        e.mix_drawdown,
                    ]
                    for e in found
                ],
            ),
            "Sleeve figures use trading days (252 a year); swarm and mix figures use calendar days (365) "
            "over 2019-06 to 2024-12 and the swarm's own unsized daily returns.",
            "## Prop simulator: the swarm alone against 75% swarm and 25% sleeve (32-cell no-clock static "
            "floor family, both P2 layers, 30 bps a side)",
            markdown_table(
                [
                    "swap",
                    "size",
                    "swarm P(pass within a year)",
                    "mix P(pass)",
                    "swarm stuck",
                    "mix stuck",
                ],
                [[e.swap, *r[:1], *r[1:3], *r[3:]] for e in found for r in e.prop],
            ),
            "## Each instrument alone at the base swap (from the first day all four have a rule output)",
            markdown_table(
                ["instrument", "Sharpe", "max drawdown", "share of days with a return"], by_instrument(bars)
            ),
            "## The sleeve restricted to what each firm lists (descriptive)",
            markdown_table(["firm", "instruments", "Sharpe", "max drawdown"], by_firm(bars)),
            "## By calendar year at the base swap",
            markdown_table(["year", "sleeve return", "swarm return", "correlation"], by_year(bars, row)),
            "## Worst 20 days",
            markdown_table(
                ["series", "worst 20-day return"],
                [
                    ["sleeve (base swap)", worst_20_day(sleeve.returns[sleeve.returns.index >= START_SHORT])],
                    ["crypto swarm", worst_20_day(row.returns)],
                    ["75/25 mix", worst_20_day(combined)],
                ],
            ),
            "## Limits",
            "ETF proxies stand in for CFDs whose prices, spreads and funding were not read; `ensemble_rule` "
            "annualises volatility with 365 days, so on 252-day data it holds smaller positions than "
            "intended (kept, not retuned); the sample is one long equity bull market; a correlation near "
            "zero on 5.5 years of crypto history can change in the next crash. A pass justifies a paper "
            "account on the sleeve, not an order. The 2025+ data of these instruments has not been read.",
        ]
    )
