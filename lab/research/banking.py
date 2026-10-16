"""Profit-banking simulation: what moving part of the gains to a bank balance does to total wealth.

Pre-registered in docs/research/preregistration-banking.md before it was run. It is an accounting simulation
of the shadow candidate's pre-2025 net returns, not a search for edge, so it adds no trials.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR
from lab.research.improve import RATE_SERIES, daily_cash_rate
from lab.research.portfolio import CANDIDATE, ETH_DAILY, candidate_returns
from lab.research.report import markdown_table
from lab.research.split import training

START_VALUE = 10_000.0
HINDSIGHT_STARTS = (pd.Timestamp("2017-12-17", tz="UTC"), pd.Timestamp("2021-11-10", tz="UTC"))


class Rule(NamedTuple):
    """A banking rule applied at each calendar quarter end."""

    name: str
    share: float
    mode: str  # "none", "hwm" (bank a share of the gain above the high-water mark) or "rebalance"


RULES = (
    Rule("none", 0.0, "none"),
    Rule("bank-25", 0.25, "hwm"),
    Rule("bank-50", 0.50, "hwm"),
    Rule("rebalance-50", 0.50, "rebalance"),
)


def quarter_ends(index: pd.DatetimeIndex) -> pd.Series:
    """True on the last available day of each calendar quarter."""
    quarter = index.tz_localize(None).to_period("Q")
    last = pd.Series(index, index=index).groupby(quarter).transform("max")
    return pd.Series(index == last, index=index)


def apply_rule(rule: Rule, sleeve: float, bank: float, mark: float) -> tuple[float, float, float]:
    """The sleeve, bank and high-water mark after a quarter-end banking step."""
    if rule.mode == "hwm" and sleeve > mark:
        moved = rule.share * (sleeve - mark)
        return sleeve - moved, bank + moved, sleeve - moved
    if rule.mode == "rebalance":
        total = sleeve + bank
        return total * rule.share, total * (1 - rule.share), mark
    return sleeve, bank, mark


def simulate(returns: pd.Series, rate: pd.Series, rule: Rule, start: pd.Timestamp) -> pd.DataFrame:
    """Daily sleeve and bank values from `start`; the bank earns `rate` and nothing returns to the sleeve
    except under the rebalancing rule."""
    window = returns[returns.index >= start]
    ends = quarter_ends(window.index)
    sleeve, bank, mark = START_VALUE, 0.0, START_VALUE
    rows = []
    for day, daily, cash in zip(window.index, window, rate.reindex(window.index), strict=True):
        sleeve, bank = sleeve * (1.0 + daily), bank * (1.0 + cash)
        if ends[day]:
            sleeve, bank, mark = apply_rule(rule, sleeve, bank, mark)
        rows.append((sleeve, bank))
    return pd.DataFrame(rows, index=window.index, columns=["sleeve", "bank"])


def summary_row(rule: Rule, values: pd.DataFrame) -> list[object]:
    """Final multiple, CAGR, drawdown and floor of total wealth, plus the final bank and sleeve."""
    total = values["sleeve"] + values["bank"]
    final = float(total.iloc[-1] / START_VALUE)
    years = len(total) / PER_YEAR
    return [
        rule.name,
        final,
        final ** (1 / years) - 1.0,
        max_drawdown(total.pct_change().fillna(0.0)),
        float(total.min() / START_VALUE),
        float(values["bank"].iloc[-1]),
        float(values["sleeve"].iloc[-1]),
    ]


def banking_tables(returns: pd.Series, rate: pd.Series) -> list[str]:
    """One table per start date."""
    columns = [
        "rule",
        "final multiple",
        "CAGR",
        "max DD (total)",
        "lowest multiple",
        "bank (USD)",
        "sleeve (USD)",
    ]
    starts = [returns.index.min(), *HINDSIGHT_STARTS]
    out = []
    for start in starts:
        rows = [summary_row(rule, simulate(returns, rate, rule, start)) for rule in RULES]
        out += [f"## Starting {start:%Y-%m-%d}, 10,000 USD", markdown_table(columns, rows)]
    return out


READING = (
    "How to read it: banking lowers the final multiple, because money in the bank no longer compounds in "
    "the sleeve. The `bank-` rules only move out gains above the previous mark, so they do not protect the "
    "starting capital: the lowest multiple is unchanged in these histories, and the benefit shows up as a "
    "smaller drawdown of total wealth and a bank balance that cannot fall with the sleeve. `rebalance-50` "
    "also tops the sleeve up after losses and protects more, at a much larger cost in growth. The two later "
    "start dates are BTC cycle peaks, chosen with hindsight to show how much the start date matters. The "
    "window is one history in which the strategy did well, so it flatters the sleeve; the protected amount "
    "is only what has already been banked, and the bank carries its own bank and issuer risk."
)


def banking_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered simulation on pre-2025 data."""
    btc, eth = training(store.read(DAILY)), training(store.read(ETH_DAILY))
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    returns = candidate_returns(btc, eth)[CANDIDATE]
    rate = daily_cash_rate(store.read(RATE_SERIES), returns.index)
    return "\n\n".join(
        [
            "# Profit banking: a simulation on the shadow candidate",
            "Generated by `lab research banking`. Pre-registered in "
            "`docs/research/preregistration-banking.md` before it ran. "
            f"Pre-2025 daily net returns of `{CANDIDATE}` ({returns.index.min():%Y-%m-%d} to "
            f"{returns.index.max():%Y-%m-%d}); the bank earns the fed funds rate; banking happens at each "
            "calendar quarter end. The 2025+ holdout is not read. This is accounting, not a search for edge, "
            "and it adds no trials.",
            *banking_tables(returns, rate),
            READING,
        ]
    )
