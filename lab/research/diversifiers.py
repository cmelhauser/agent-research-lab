"""Diversifier sleeves for the crypto ensemble: trend on gold, Treasuries, equities and commodities, and
managed futures, combined with the crypto bucket.

Pre-registered in docs/research/preregistration-diversifiers.md before any sleeve was run. Pre-2025 data only,
from 2019-06-01. ETF sleeves use Yahoo adjusted closes (total return), a signal at one close is acted on one
trading day later, and each switch costs 10 bps per side.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import pandas as pd

from lab.backtest.engine import Costs
from lab.backtest.metrics import annualized_sharpe
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR
from lab.research.ensemble import COSTS, stats_row
from lab.research.ensemble_two import FILTERS, START, build_legs
from lab.research.moments import judge_all
from lab.research.portfolio import CANDIDATE, ETH_DAILY, yearly_rows
from lab.research.report import markdown_table
from lab.research.split import training

BUCKET, ENSEMBLE = "crypto bucket", "ensemble"
SLEEVES = ("defensive-trend", "faber-4", "managed-futures")
N_TRIALS = 40  # the thirty-six already counted, three sleeves, and the ensemble
MAX_WEEKLY_CORR = 0.35
TREND_DAYS = 200
CASH = "BIL"
DATASET = "yahoo/daily/{}"
# Each sleeve: (ticker, weight, uses the 200-day rule)
RULES = {
    "defensive-trend": (("GLD", 0.5, True), ("IEF", 0.5, True)),
    "faber-4": (("SPY", 0.25, True), ("IEF", 0.25, True), ("GLD", 0.25, True), ("PDBC", 0.25, True)),
    "managed-futures": (("DBMF", 1.0, False),),
}


def load_prices(store: Store, ticker: str) -> pd.Series:
    """Adjusted closes of one ticker on its trading days."""
    frame = store.read(DATASET.format(ticker)).sort_values(EVENT_TIME)
    series = frame.set_index(EVENT_TIME)["adjclose"].astype(float)
    series.index = pd.DatetimeIndex(series.index)
    return series


def asset_returns(price: pd.Series, cash: pd.Series, trend: bool, costs: Costs = COSTS) -> pd.Series:
    """Daily return of holding `price` (or `cash` while its 200-day rule is off), on trading days."""
    change, cash_change = price.pct_change(), cash.pct_change().reindex(price.index).fillna(0.0)
    if not trend:
        return change.fillna(0.0)
    signal = (price > price.rolling(TREND_DAYS).mean()).astype(float)
    position = signal.shift(2).fillna(0.0)  # seen at one close, acted on at the next, earned from there
    switching = position.diff().abs().fillna(0.0) * 2 * costs.per_side  # sell one, buy the other
    return (position * change + (1.0 - position) * cash_change).fillna(0.0) - switching


def sleeve_returns(prices: dict[str, pd.Series], name: str, costs: Costs = COSTS) -> pd.Series:
    """A sleeve's daily return on trading days (weights are rebalanced daily)."""
    cash = prices[CASH]
    parts = []
    for ticker, weight, trend in RULES[name]:
        parts.append(weight * asset_returns(prices[ticker], cash, trend, costs))
    return pd.concat(parts, axis=1).sum(axis=1, min_count=1)


def on_calendar(returns: pd.Series, index: pd.DatetimeIndex) -> pd.Series:
    """The sleeve's returns on calendar days: nothing is earned on days its market is closed."""
    return returns.reindex(index).fillna(0.0)


def weekly(returns: pd.Series) -> pd.Series:
    """Compounded weekly returns (weeks ending Sunday)."""
    return (1.0 + returns.tz_localize(None)).resample("W").prod() - 1.0


class Entry(NamedTuple):
    """Whether a sleeve earns a place in the ensemble."""

    name: str
    sharpe: float
    corr: float
    corr_2022: float
    joins: bool


def entry_tests(returns: pd.DataFrame) -> list[Entry]:
    """The pre-registered entry rule for every sleeve."""
    out = []
    for name in SLEEVES:
        corr = float(weekly(returns[name]).corr(weekly(returns[BUCKET])))
        year = returns.index.year == 2022
        corr_2022 = float(weekly(returns[name][year]).corr(weekly(returns[BUCKET][year])))
        value = annualized_sharpe(returns[name], PER_YEAR)
        out.append(Entry(name, value, corr, corr_2022, value > 0 and corr <= MAX_WEEKLY_CORR))
    return out


def build_returns(
    btc: pd.DataFrame,
    eth: pd.DataFrame,
    series: dict[str, pd.DataFrame],
    prices: dict[str, pd.Series],
    costs: Costs = COSTS,
) -> pd.DataFrame:
    """The crypto bucket and the three sleeves on common calendar days from 2019-06-01."""
    legs = build_legs(btc, eth, series, costs)
    bucket = (legs[CANDIDATE].returns + legs["dollar-weak"].returns) / 2
    index = bucket.index[bucket.index >= START]
    frame = pd.DataFrame({BUCKET: bucket.reindex(index)})
    for name in SLEEVES:
        frame[name] = on_calendar(sleeve_returns(prices, name, costs), index)
    return frame


def mix_rows(returns: pd.DataFrame, joined: list[str]) -> list[list[object]]:
    """Descriptive: the bucket with the average of the joined sleeves at 100/0, 75/25 and 50/50."""
    average = returns[joined].mean(axis=1)
    rows = []
    for share in (1.0, 0.75, 0.5):
        mixed = share * returns[BUCKET] + (1.0 - share) * average
        rows.append(stats_row(f"{share:.0%} crypto bucket, {1 - share:.0%} sleeves", mixed))
    return rows


def decision_text(entries: list[Entry], verdict) -> str:
    """The pre-registered outcome in words."""
    joined = [e.name for e in entries if e.joins]
    if not joined:
        return "**No sleeve earns a place, so no ensemble is built.** Nothing changes."
    names = ", ".join(f"`{n}`" for n in joined)
    if verdict.verdict.qualifies:
        outcome = "meets the replacement rule"
    elif verdict.risk_reducer:
        outcome = "meets the risk-reducer rule"
    else:
        outcome = "meets neither rule, so nothing changes"
    return f"**Joined the ensemble: {names}. The ensemble {outcome}.**"


def diversifiers_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study on pre-2025 daily data."""
    frames = {}
    for key, dataset in (("btc", DAILY), ("eth", ETH_DAILY)):
        frames[key] = training(store.read(dataset))
        frames[key][EVENT_TIME] = pd.to_datetime(frames[key][EVENT_TIME])
    series = {dataset: training(store.read(dataset)) for dataset, _ in FILTERS.values()}
    tickers = {t for rule in RULES.values() for t, _, _ in rule} | {CASH}
    prices = {t: load_prices(store, t) for t in tickers}
    prices = {t: p[p.index < pd.Timestamp("2025-01-01", tz="UTC")] for t, p in prices.items()}
    returns = build_returns(frames["btc"], frames["eth"], series, prices)
    entries = entry_tests(returns)
    joined = [e.name for e in entries if e.joins]
    verdicts = []
    if joined:
        returns[ENSEMBLE] = returns[[BUCKET, *joined]].mean(axis=1)
        verdicts = judge_all(returns[[BUCKET, ENSEMBLE]], (ENSEMBLE,), N_TRIALS, base=BUCKET)
    sections = [
        "# Diversifier sleeves for the crypto ensemble",
        "Generated by `lab research diversifiers`. Pre-registered in "
        "`docs/research/preregistration-diversifiers.md` before any sleeve was run. "
        f"{len(returns)} calendar days, {returns.index.min():%Y-%m-%d} to {returns.index.max():%Y-%m-%d}. "
        f"The crypto bucket is the equal-weight average of {CANDIDATE} and dollar-weak. ETF sleeves earn "
        "nothing on days their market is closed. The 2025+ data is not read.",
        decision_text(entries, verdicts[0] if verdicts else None),
        "## Headline numbers",
        markdown_table(
            ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
            [stats_row(c, returns[c]) for c in returns],
        ),
        f"## Who earns a place (Sharpe above 0, weekly correlation with bucket at most {MAX_WEEKLY_CORR})",
        markdown_table(
            ["sleeve", "Sharpe", "weekly correlation", "weekly correlation in 2022", "joins"],
            [[e.name, e.sharpe, e.corr, e.corr_2022, e.joins] for e in entries],
        ),
    ]
    if verdicts:
        v = verdicts[0]
        sections += [
            f"## The ensemble against the crypto bucket ({N_TRIALS} trials for the Deflated Sharpe)",
            markdown_table(
                ["P(Sharpe > bucket)", "drawdown no larger", "DSR", "vol ratio", "replaces", "risk reducer"],
                [
                    [
                        v.verdict.p_better,
                        v.verdict.drawdown_ok,
                        v.verdict.dsr,
                        v.vol_ratio,
                        v.verdict.qualifies,
                        v.risk_reducer,
                    ]
                ],
            ),
            "## Descriptive, not a decision input: the bucket with the average of the joined sleeves",
            markdown_table(["mix", "Sharpe", "annual vol", "max DD", "CAGR"], mix_rows(returns, joined)),
        ]
    sections += [
        "## Sharpe by calendar year",
        markdown_table(["year", *returns.columns], yearly_rows(returns)),
    ]
    return "\n\n".join(sections)
