"""Improvements study: realistic costs, interest on flat days, a breakout signal, inverse-volatility weights.

Pre-registered in docs/research/preregistration-improvements.md before any of it was run. Pre-2025 data only.
The variants are judged against the shadow candidate `btc+eth-ensemble` with the same decision rule as the
portfolio study.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR, cagr, sma_trend, vol_target
from lab.research.portfolio import (
    CANDIDATE,
    ENSEMBLE_WINDOWS,
    ETH_DAILY,
    INCUMBENT,
    Verdict,
    chosen,
    ensemble_rule,
    judge,
    single_rule,
    yearly_rows,
)
from lab.research.report import markdown_table
from lab.research.split import training

COST_LEVELS = (10.0, 25.0, 50.0)  # total bps per side
DONCHIAN_WINDOWS = (20, 50, 100, 200)
VOL_WINDOW = 60
RATE_SERIES = "fred/EFFR"
BREAKOUT = "breakout-ensemble"
INVERSE_VOL = "inverse-vol"
NEW_VARIANTS = (BREAKOUT, INVERSE_VOL)
N_TRIALS = 15  # ten classical rules, three portfolio candidates, two variants


def donchian_state(close: pd.Series, window: int) -> pd.Series:
    """Long (1) after a close above the previous `window` closes' high, flat after one below the previous
    `window // 2` closes' low; flat until `window` bars of history exist."""
    values = close.to_numpy(float)
    exit_window = max(window // 2, 1)
    state, out = 0.0, np.zeros(len(values))
    for i in range(window, len(values)):
        if state == 0.0 and values[i] > values[i - window : i].max():
            state = 1.0
        elif state == 1.0 and values[i] < values[i - exit_window : i].min():
            state = 0.0
        out[i] = state
    return pd.Series(out, index=close.index)


def breakout_rule(close: pd.Series) -> pd.Series:
    """Mean of the four SMA and four Donchian indicators, times the volatility target."""
    indicators = [sma_trend(close, w) for w in ENSEMBLE_WINDOWS]
    indicators += [donchian_state(close, w) for w in DONCHIAN_WINDOWS]
    return pd.concat(indicators, axis=1).mean(axis=1) * vol_target(close)


class Leg(NamedTuple):
    """One rule on one asset: daily net returns and the exposure actually held each day."""

    returns: pd.Series
    held: pd.Series


def run_leg(frame: pd.DataFrame, rule, costs: Costs) -> Leg:
    """Backtest `rule` on one asset's daily bars."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    position = rule(bars["close"])
    result = backtest(bars, position, costs)
    held = position.shift(1).fillna(0.0)
    held.index = result.returns.index
    return Leg(result.returns, held)


def average(a: Leg, b: Leg) -> Leg:
    """Equal-capital combination of two legs on their common dates."""
    index = a.returns.index.intersection(b.returns.index)
    return Leg(
        (a.returns.reindex(index) + b.returns.reindex(index)) / 2,
        (a.held.reindex(index) + b.held.reindex(index)) / 2,
    )


def strategies(btc: pd.DataFrame, eth: pd.DataFrame, costs: Costs) -> dict[str, Leg]:
    """The incumbent, the shadow candidate and the two new variants, on their common dates."""
    btc_single, btc_ens = run_leg(btc, single_rule, costs), run_leg(btc, ensemble_rule, costs)
    eth_ens = run_leg(eth, ensemble_rule, costs)
    out = {INCUMBENT: btc_single, CANDIDATE: average(btc_ens, eth_ens)}
    out[BREAKOUT] = average(run_leg(btc, breakout_rule, costs), run_leg(eth, breakout_rule, costs))
    out[INVERSE_VOL] = inverse_vol(btc, eth, btc_ens, eth_ens)
    common = out[INCUMBENT].returns.index
    for leg in out.values():
        common = common.intersection(leg.returns.index)
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in out.items()}


def inverse_vol(btc: pd.DataFrame, eth: pd.DataFrame, btc_leg: Leg, eth_leg: Leg) -> Leg:
    """The candidate's two legs weighted by 1 / trailing volatility, using data through the previous day."""
    vol = {}
    for name, frame in (("btc", btc), ("eth", eth)):
        ordered = frame.sort_values(EVENT_TIME).set_index(EVENT_TIME)["close"]
        vol[name] = np.log(ordered).diff().rolling(VOL_WINDOW).std()
    inverse = pd.DataFrame({k: 1.0 / v for k, v in vol.items()}).shift(1)
    weight = (inverse["btc"] / inverse.sum(axis=1)).reindex(btc_leg.returns.index).fillna(0.5)
    weight = weight.reindex(btc_leg.returns.index.intersection(eth_leg.returns.index))
    b, e = btc_leg.returns.reindex(weight.index), eth_leg.returns.reindex(weight.index)
    held = weight * btc_leg.held.reindex(weight.index) + (1 - weight) * eth_leg.held.reindex(weight.index)
    return Leg(weight * b + (1 - weight) * e, held)


def daily_cash_rate(rates: pd.DataFrame, index: pd.Index) -> pd.Series:
    """The daily interest rate known at the start of each day (annual percent / 365, first-release values)."""
    known = rates.sort_values(AVAILABLE_AT)[[AVAILABLE_AT, "value"]]
    days = pd.DataFrame({EVENT_TIME: pd.to_datetime(index, utc=True)}).sort_values(EVENT_TIME)
    merged = pd.merge_asof(days, known, left_on=EVENT_TIME, right_on=AVAILABLE_AT, direction="backward")
    return pd.Series(merged["value"].fillna(0.0).to_numpy() / 100.0 / 365.0, index=index)


def with_interest(leg: Leg, rate: pd.Series) -> pd.Series:
    """Returns plus interest on the share of capital that was not invested."""
    return leg.returns + (1.0 - leg.held) * rate.reindex(leg.returns.index)


def stats_row(name: str, returns: pd.Series) -> list[object]:
    """Sharpe, maximum drawdown and CAGR."""
    return [name, annualized_sharpe(returns, PER_YEAR), max_drawdown(returns), cagr(returns)]


def cost_rows(btc: pd.DataFrame, eth: pd.DataFrame) -> list[list[object]]:
    """The incumbent and the shadow candidate at each cost level."""
    rows = []
    for bps in COST_LEVELS:
        legs = strategies(btc, eth, Costs(bps / 2, bps / 2))
        for name in (INCUMBENT, CANDIDATE):
            rows.append([f"{bps:g}", *stats_row(name, legs[name].returns)])
    return rows


def interest_rows(legs: dict[str, Leg], rate: pd.Series) -> list[list[object]]:
    """The incumbent and the shadow candidate with and without interest on flat days."""
    rows = []
    for name in (INCUMBENT, CANDIDATE):
        base, paid = legs[name].returns, with_interest(legs[name], rate)
        rows.append(
            [
                name,
                float(1.0 - legs[name].held.mean()),
                annualized_sharpe(base, PER_YEAR),
                annualized_sharpe(paid, PER_YEAR),
                max_drawdown(paid),
                cagr(base),
                cagr(paid),
            ]
        )
    return rows


def decision_text(verdicts: list[Verdict]) -> str:
    """The pre-registered outcome in words."""
    winner = chosen(verdicts)
    if winner is None:
        return (
            "**Neither new variant qualifies; the shadow candidate stays as it is.** The result is negative: "
            "a breakout signal and inverse-volatility weights did not meet the pre-registered bar."
        )
    return (
        f"**`{winner.name}` qualifies.** It becomes a second shadow paper account. It has no holdout to "
        "pass (2025+ was already read for its closest relative), so forward paper trading is its only "
        "further evidence."
    )


def improvements_report(store: Store, _args: argparse.Namespace) -> str:
    """All four pre-registered parts on pre-2025 daily bars."""
    btc, eth = training(store.read(DAILY)), training(store.read(ETH_DAILY))
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    legs = strategies(btc, eth, Costs(5.0, 5.0))
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    rate = daily_cash_rate(store.read(RATE_SERIES), returns.index)
    judging = returns[[CANDIDATE, *NEW_VARIANTS]]
    verdicts = judge(judging, CANDIDATE, NEW_VARIANTS, N_TRIALS)
    first, last = returns.index.min(), returns.index.max()
    verdict_columns = [
        "variant",
        "P(Sharpe > candidate)",
        "5% of Sharpe diff",
        "95% of Sharpe diff",
        "drawdown no larger",
        "DSR",
        "qualifies",
    ]
    return "\n\n".join(
        [
            "# Improvements study: costs, interest, a breakout signal, inverse-volatility weights",
            "Generated by `lab research improvements`. Pre-registered in "
            "`docs/research/preregistration-improvements.md` before it ran. "
            f"{len(returns)} daily bars, {first:%Y-%m-%d} to {last:%Y-%m-%d}, the same dates for every row. "
            "The 2025+ holdout is not read.",
            "## A. Higher costs (total bps per side)",
            markdown_table(["bps", "strategy", "Sharpe", "max DD", "CAGR"], cost_rows(btc, eth)),
            "## B. Interest on flat days (upper bound: effective federal funds rate on uninvested capital)",
            markdown_table(
                [
                    "strategy",
                    "share flat",
                    "Sharpe",
                    "Sharpe + interest",
                    "max DD + interest",
                    "CAGR",
                    "CAGR + interest",
                ],
                interest_rows(legs, rate),
            ),
            "A Coinbase USD balance does not earn this rate, so this is how much is on the table, "
            "not what the account would receive.",
            f"## C and D. New variants against {CANDIDATE} ({N_TRIALS} trials for the Deflated Sharpe)",
            decision_text(verdicts),
            markdown_table(
                ["strategy", "Sharpe", "max DD", "CAGR"], [stats_row(c, returns[c]) for c in returns]
            ),
            markdown_table(
                verdict_columns,
                [[v.name, v.p_better, v.low, v.high, v.drawdown_ok, v.dsr, v.qualifies] for v in verdicts],
            ),
            "The bars: probability at least 0.8, drawdown no larger than the candidate's, Deflated Sharpe at "
            "least 0.75.",
            "## Sharpe by calendar year",
            markdown_table(["year", *returns.columns], yearly_rows(returns)),
        ]
    )
