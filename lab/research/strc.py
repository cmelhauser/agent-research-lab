"""Banking into STRC instead of cash: an accounting simulation.

Pre-registered in docs/research/preregistration-strc.md before the STRC prices were fetched. Not investment
advice and not a search for edge (no trials). STRC is Strategy Inc's variable-rate perpetual preferred stock;
its history only starts in July 2025, so this covers about fifteen months. The sleeve is the shadow
candidate's net returns on the same dates (already read for its spent holdout, so nothing here can retune it).
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import max_drawdown
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.banking import RULES, START_VALUE, Rule, apply_rule, quarter_ends
from lab.research.classical import DAILY
from lab.research.improve import RATE_SERIES, daily_cash_rate
from lab.research.portfolio import CANDIDATE, ETH_DAILY, candidate_returns
from lab.research.report import markdown_table

STRC_DATASET = "yahoo/daily/STRC"
DESTINATIONS = ("T-bills (fed funds)", "STRC", "half and half")
OBSERVED_FALL = 0.255  # STRC's largest closing drawdown so far (2026-06-26), from the research notes
BANK_RULES = tuple(rule for rule in RULES if rule.mode in {"none", "hwm"})


class Balances(NamedTuple):
    """The sleeve and the two parts of the bank."""

    sleeve: float
    cash: float
    strc: float


def strc_returns(frame: pd.DataFrame, now: pd.Timestamp) -> pd.Series:
    """STRC's daily total return from the adjusted close, using only days already available at `now`."""
    known = frame[frame[AVAILABLE_AT] <= now].sort_values(EVENT_TIME)
    series = known.set_index(EVENT_TIME)["adjclose"].pct_change().fillna(0.0)
    series.index = pd.DatetimeIndex(series.index)
    return series


def deposit(destination: str, balances: Balances, moved: float) -> Balances:
    """Put newly banked money where `destination` says; the half-and-half bank is rebalanced."""
    if destination == "STRC":
        return balances._replace(strc=balances.strc + moved)
    if destination == "half and half":
        half = (balances.cash + balances.strc + moved) / 2
        return balances._replace(cash=half, strc=half)
    return balances._replace(cash=balances.cash + moved)


def step(
    balances: Balances, mark: float, daily: tuple[float, float, float], plan: tuple[Rule, str], ends: bool
) -> tuple[Balances, float]:
    """One day: grow the sleeve, the cash and the STRC holding, then bank at a quarter end."""
    rule, destination = plan
    sleeve, cash, tail = daily
    balances = Balances(
        balances.sleeve * (1 + sleeve), balances.cash * (1 + cash), balances.strc * (1 + tail)
    )
    if ends:
        bank = balances.cash + balances.strc
        new_sleeve, new_bank, mark = apply_rule(rule, balances.sleeve, bank, mark)
        balances = deposit(destination, balances._replace(sleeve=new_sleeve), new_bank - bank)
    return balances, mark


def simulate(
    returns: pd.Series, cash_rate: pd.Series, strc: pd.Series, rule: Rule, destination: str
) -> pd.DataFrame:
    """Daily sleeve and bank balances when the bank goes to `destination` at each quarter end."""
    ends = quarter_ends(returns.index)
    balances, mark = Balances(START_VALUE, 0.0, 0.0), START_VALUE
    daily = zip(returns, cash_rate.reindex(returns.index), strc.reindex(returns.index), strict=True)
    rows = []
    for day, today in zip(returns.index, daily, strict=True):
        balances, mark = step(balances, mark, today, (rule, destination), bool(ends[day]))
        rows.append((balances.sleeve, balances.cash + balances.strc))
    return pd.DataFrame(rows, index=returns.index, columns=["sleeve", "bank"])


def summary_row(rule: Rule, destination: str, values: pd.DataFrame, strc: pd.Series) -> list[object]:
    """Final multiple, total drawdown, bank balance and the stress from a repeat of STRC's worst fall."""
    total = values["sleeve"] + values["bank"]
    peak_bank = float(values["bank"].max())
    exposure = {"T-bills (fed funds)": 0.0, "STRC": 1.0, "half and half": 0.5}[destination]
    return [
        rule.name,
        destination,
        float(total.iloc[-1] / START_VALUE),
        max_drawdown(total.pct_change().fillna(0.0)),
        float(values["bank"].iloc[-1]),
        peak_bank * exposure * OBSERVED_FALL,
        max_drawdown(strc) if exposure else 0.0,
    ]


def strc_tables(returns: pd.Series, cash_rate: pd.Series, strc: pd.Series) -> list[str]:
    """One table covering every rule and destination."""
    rows = [
        summary_row(rule, destination, simulate(returns, cash_rate, strc, rule, destination), strc)
        for rule in BANK_RULES
        for destination in (DESTINATIONS if rule.mode != "none" else DESTINATIONS[:1])
    ]
    columns = [
        "rule",
        "bank goes to",
        "final multiple",
        "max DD (total)",
        "bank (USD)",
        "loss in bank if STRC falls 25.5% at its largest",
        "STRC's own max drawdown in the window",
    ]
    return [markdown_table(columns, rows)]


def per_thousand_rows(cash_rate: pd.Series, strc: pd.Series) -> list[list[object]]:
    """Context: what 1,000 USD put into each destination on the first day would have become."""
    rows = []
    for name, daily in (("T-bills (fed funds)", cash_rate), ("STRC", strc)):
        value = (1.0 + daily).cumprod() * 1000.0
        rows.append([name, float(value.iloc[-1]), float(value.iloc[-1] / 1000.0 - 1.0), max_drawdown(daily)])
    return rows


def strc_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered simulation on the STRC window."""
    now = pd.Timestamp.now(tz="UTC")
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    strc = strc_returns(store.read(STRC_DATASET), now)
    sleeve = candidate_returns(btc, eth)[CANDIDATE]
    index = sleeve.index[(sleeve.index >= strc.index.min()) & (sleeve.index <= strc.index.max())]
    returns, strc = sleeve.reindex(index), strc.reindex(index).fillna(0.0)  # STRC does not trade at weekends
    cash_rate = daily_cash_rate(store.read(RATE_SERIES), index)
    return "\n\n".join(
        [
            "# Banking into STRC instead of cash: a simulation",
            "Generated by `lab research strc`. Pre-registered in `docs/research/preregistration-strc.md` "
            f"before the STRC prices were fetched. {len(index)} daily bars, {index.min():%Y-%m-%d} to "
            f"{index.max():%Y-%m-%d} (STRC's whole listed history). The sleeve is the shadow candidate's net "
            "returns; the bank earns the fed funds rate, STRC's total return, or half of each. This is "
            "accounting, not investment advice, and it adds no trials. Spreads and costs on STRC are "
            "ignored, which flatters it.",
            *strc_tables(returns, cash_rate, strc),
            f"The sleeve ended at {float((1 + returns).prod()):.2f}x over this window, so it rarely rose "
            "above its high-water mark and very little was banked: the destination barely matters here.",
            "## Context, added after seeing how little was banked: 1,000 USD put in on the first day",
            markdown_table(
                ["destination", "value (USD)", "return", "max drawdown"], per_thousand_rows(cash_rate, strc)
            ),
            "How to read it: the point of banking is protection, and STRC does not provide it. Its 12% "
            "dividend pays for credit risk on a B- rated, Bitcoin-linked issuer, and its price fell about "
            f"{OBSERVED_FALL:.1%} in the same Bitcoin downturn that a trend strategy is built to "
            "sidestep, so money banked in it can fall together with the sleeve. The window is "
            f"{(index.max() - index.min()).days / 365.25:.1f} years of one phase of the cycle, so the table "
            "says what happened, not what to expect. The last column shows the loss a repeat of the "
            "observed fall would cause at the largest bank balance. Nothing here says STRC is or is not "
            "a good investment.",
        ]
    )


def watch_text(frame: pd.DataFrame, now: pd.Timestamp) -> str:
    """A short watch-only note on STRC from stored data: last close, week change, drawdown, dividend."""
    known = frame[frame[AVAILABLE_AT] <= now].sort_values(EVENT_TIME).reset_index(drop=True)
    if len(known) < 6:
        return "STRC watch: not enough stored days yet (run `lab data yahoo-daily STRC`)."
    close, last = known["close"], known.iloc[-1]
    week = float(close.iloc[-1] / close.iloc[-6] - 1.0)
    high = float(close.max())
    paid = known[known["dividend"] > 0]
    dividend = (
        f"last dividend {float(paid['dividend'].iloc[-1]):.2f} per share on "
        f"{paid[EVENT_TIME].iloc[-1]:%Y-%m-%d}"
        if len(paid)
        else "no dividend recorded"
    )
    return (
        f"STRC watch (watch-only: no position is held and this is not advice). Last close "
        f"{float(last['close']):.2f} on {last[EVENT_TIME]:%Y-%m-%d}; {week:+.1%} over five trading days; "
        f"{float(close.iloc[-1] / high - 1.0):+.1%} from its highest close ({high:.2f}); lowest close "
        f"{float(close.min()):.2f}; {int((close < 95).sum())} closes below 95; {dividend}."
    )
