"""The swarm on a longer history: the crypto swarm from 2017-09-01 and the full swarm from 2019-06-01.

Pre-registered in docs/research/preregistration-analog.md (second half) before any result was computed. No new
trials and no tuning: the members, equal votes, the P2 sizer and the daily guard are the swarm's own. Only
data before 2025-01-01 is read. Funding before Binance's series starts (2020) is charged at each coin's
2020-24 mean daily rate, so unknown funding is charged, not ignored.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import PER_YEAR, rules
from lab.research.ensemble_two import FILTERS, filter_leg
from lab.research.hypothetical import CRYPTO, ENSEMBLE, account_returns
from lab.research.improve import average, run_leg
from lab.research.portfolio import ensemble_rule
from lab.research.prop import (
    BOTH,
    COINS,
    EVERY,
    FUNDING,
    HOURLY_BARS,
    YEAR,
    Paths,
    basket,
    coin_held,
    daily_funding,
    decision_family,
    hourly_matrix,
    load_inputs,
    run_evaluation,
    score_rules,
    summarise,
)
from lab.research.report import markdown_table
from lab.research.split import HOLDOUT_START, training
from lab.research.split_account import TYPICAL

COSTS = Costs(20.0, 10.0)  # 30 bps per side, the decision level
START_LONG = pd.Timestamp("2017-09-01", tz="UTC")  # ETH hourly bars start
START_SHORT = pd.Timestamp("2019-06-01", tz="UTC")  # the first simulator runs, and the ETF sleeves
SIZES = (0.5, 0.75, 1.0)
FUNDING_FROM, FUNDING_TO = pd.Timestamp("2020-01-01", tz="UTC"), HOLDOUT_START


class Row(NamedTuple):
    """One swarm over one window."""

    swarm: str
    start: pd.Timestamp
    returns: pd.Series
    paths: Paths


def filled_funding(store: Store, dataset: str, index: pd.Index) -> np.ndarray:
    """Daily funding per day of `index`, with the 2020-24 mean charged where the series has no value."""
    series = daily_funding(store, dataset)
    inside = series[(series.index >= FUNDING_FROM) & (series.index < FUNDING_TO)]
    return series.reindex(index).fillna(float(inside.mean())).to_numpy()


def trio_returns(btc: pd.DataFrame, eth: pd.DataFrame, series: dict, costs: Costs) -> pd.Series:
    """The first three members' equal-vote daily returns on their common days (no ETF part, no start cut)."""
    bars = btc.sort_values(EVENT_TIME).reset_index(drop=True)
    incumbent = backtest(bars, rules(bars["close"])[INCUMBENT], costs).returns
    shadow = average(run_leg(btc, ensemble_rule, costs), run_leg(eth, ensemble_rule, costs)).returns
    dollar_dataset, window = FILTERS["dollar-weak"]
    dollar = filter_leg(btc, eth, series[dollar_dataset], window, costs).returns
    frame = pd.DataFrame({"incumbent": incumbent, "shadow": shadow, "dollar-weak": dollar}).dropna()
    return frame.mean(axis=1)


def make_row(store: Store, name: str, full: pd.Series, start: pd.Timestamp, inputs: tuple) -> Row:
    """One swarm over one window: its returns, and hourly paths at its share of the crypto legs."""
    weights, hourly, share = inputs
    returns = full[(full.index >= start) & (full.index < HOLDOUT_START)]
    held = {c: share * weights[c] for c in COINS}
    fund = {c: filled_funding(store, FUNDING[c], returns.index) for c in COINS}
    closes, lows, charge = basket(held, returns.index, hourly, fund)
    return Row(name, start, returns, Paths(returns.to_numpy(), closes, lows, charge, COSTS.per_side))


def build_rows(store: Store) -> list[Row]:
    """The three swarm-over-window combinations, with hourly paths and filled funding."""
    btc, eth, series, prices = load_inputs(store)
    btc, eth = training(btc), training(eth)
    series = {k: training(v) for k, v in series.items()}
    weights = coin_held(btc, eth, series, COSTS)[CRYPTO]
    hourly = {c: hourly_matrix(store, d) for c, d in HOURLY_BARS.items()}
    trio = trio_returns(btc, eth, series, COSTS)
    four = account_returns(btc, eth, series, prices, COSTS)[ENSEMBLE]
    return [
        make_row(store, "crypto swarm (3 members)", trio, START_SHORT, (weights, hourly, 1.0)),
        make_row(store, "crypto swarm (3 members)", trio, START_LONG, (weights, hourly, 1.0)),
        make_row(store, "full swarm (4 members)", four, START_SHORT, (weights, hourly, 0.75)),
    ]


def weak_quartile_rows(rows: list[Row]) -> list[list[object]]:
    """Weak-quartile figures over the owner's 32-cell sub-family for each swarm, window and size."""
    out = []
    for row in rows:
        for size in SIZES:
            scores = [
                s for s in (score_rules(row.paths.scaled(size), r, BOTH) for r in decision_family()) if s
            ]
            s = summarise(row.swarm, size, scores)
            out.append(
                [
                    row.swarm,
                    f"{row.start:%Y-%m}",
                    size,
                    len(row.returns),
                    s.weak_pass,
                    s.weak_stuck,
                    s.median_days,
                    s.weak_survive,
                    s.income,
                ]
            )
    return out


def by_start_year(row: Row, size: float) -> list[list[object]]:
    """In the typical rule shape, how attempts fared by the calendar year they started in."""
    paths = row.paths.scaled(size)
    starts = np.arange(0, max(len(paths.daily) - YEAR, 0), EVERY)
    outcome = run_evaluation(paths, TYPICAL, starts, BOTH)
    years = row.returns.index[starts].to_series().dt.year.to_numpy()
    passed = (outcome.result == 1) & (outcome.days <= YEAR)
    failed = (outcome.result == 0) & (outcome.days <= YEAR)
    return [
        [int(y), int((years == y).sum()), float(passed[years == y].mean()), float(failed[years == y].mean())]
        for y in sorted(set(years))
    ]


def figures(returns: pd.Series) -> list[object]:
    """Sharpe, maximum drawdown and the number of days."""
    return [annualized_sharpe(returns, PER_YEAR), max_drawdown(returns), len(returns)]


def swarm_long_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered long-history verification."""
    rows = build_rows(store)
    long_row = rows[1]
    return "\n\n".join(
        [
            "# The swarm on a longer history",
            "Generated by `lab research swarm-long`. Pre-registered in "
            "`docs/research/preregistration-analog.md` (second half), no new trials, nothing tuned. "
            "Daily returns net of 30 bps per side, hourly lows and closes for the crypto legs, Binance "
            "funding "
            "charged (the 2020-24 mean before the series starts), the P2 sizer and the daily guard with the "
            "hourly fill. Data before 2025-01-01 only. The ETF part of the full swarm has no intraday move.",
            "## Weak quartile across the owner's 32-cell sub-family (no time limit, static floor)",
            markdown_table(
                [
                    "swarm",
                    "from",
                    "size",
                    "days",
                    "P(pass within a year)",
                    "stuck",
                    "median days",
                    "P(survive funded year)",
                    "median payouts (fraction of balance)",
                ],
                weak_quartile_rows(rows),
            ),
            "## Headline numbers by window (unsized returns)",
            markdown_table(
                ["swarm", "from", "Sharpe", "max drawdown", "days"],
                [[r.swarm, f"{r.start:%Y-%m}", *figures(r.returns)] for r in rows],
            ),
            f"## By the year an attempt starts: {long_row.swarm} from {long_row.start:%Y-%m} at size 0.75, "
            "one phase, 10% target, 5% daily cap, 10% static floor",
            markdown_table(
                ["start year", "attempts", "passed within a year", "failed within a year"],
                by_start_year(long_row, 0.75),
            ),
            "Verification here means: do the figures of the 2019-06 window hold, fall or rise when 21 months "
            "of earlier history, including the 2018 crash, are added? Nothing about the swarm changes "
            "with the answer.",
        ]
    )
