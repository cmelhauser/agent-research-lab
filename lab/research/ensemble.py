"""Ensemble study: four new signal agents, and an equal-weight ensemble of those that earn a place.

Pre-registered in docs/research/preregistration-ensemble.md before any agent was run. The agents are research
rules with their own daily position (not builder-trained). Pre-2025 data only, from 2018-01-01.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, deflated_sharpe, max_drawdown, sharpe
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.basket import equal_mix
from lab.research.classical import DAILY, PER_YEAR, cagr, sma_trend
from lab.research.improve import Leg, average, run_leg
from lab.research.moments import annual_vol, base_sigma, exposure, judge_all
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule, yearly_rows
from lab.research.report import markdown_table
from lab.research.split import training

START = pd.Timestamp("2018-01-01", tz="UTC")
AGENTS = ("rotation", "macro-riskon", "liquidity", "dip-buy")
ENSEMBLE = "ensemble"
N_TRIALS = 31  # the twenty-six already counted, four agents, and the ensemble
MIN_DSR, MAX_CORR = 0.75, 0.85
MACRO_DATASET = "fred/NASDAQCOM"
STABLE_DATASET = "defillama/stablecoins/total"
STRENGTH_DAYS, MACRO_DAYS, LIQUIDITY_DAYS = 90, 100, 30
COSTS = Costs(5.0, 5.0)
SWITCH_COST = COSTS.per_side


def leg_from_position(bars: pd.DataFrame, position: pd.Series, costs: Costs) -> Leg:
    """Backtest a position series on one asset's sorted bars."""
    result = backtest(bars, position, costs)
    held = position.shift(1).fillna(0.0)
    held.index = result.returns.index
    return Leg(result.returns, held)


def known_indicator(dates: pd.DatetimeIndex, series: pd.DataFrame, flag: pd.Series) -> pd.Series:
    """`flag` (computed on the observations of `series`) as known at each bar date, using only values whose
    `available_at` is not later than the bar's start."""
    right = pd.DataFrame(
        {
            AVAILABLE_AT: series[AVAILABLE_AT].to_numpy(),
            "described": series[EVENT_TIME].to_numpy(),
            "flag": flag.astype(float).to_numpy(),
        }
    ).sort_values([AVAILABLE_AT, "described"], kind="stable")  # ties: the newest observation is last
    left = pd.DataFrame({EVENT_TIME: dates}).sort_values(EVENT_TIME)
    merged = pd.merge_asof(left, right, left_on=EVENT_TIME, right_on=AVAILABLE_AT, direction="backward")
    return merged["flag"].fillna(0.0)


def macro_flag(nasdaq: pd.DataFrame) -> pd.Series:
    """True while the Nasdaq Composite is above its 100-observation average."""
    value = nasdaq.sort_values(EVENT_TIME)["value"].astype(float)
    return value > value.rolling(MACRO_DAYS).mean()


def liquidity_flag(supply: pd.DataFrame) -> pd.Series:
    """True while total stablecoin supply is higher than it was 30 observations earlier."""
    value = supply.sort_values(EVENT_TIME)["supply_usd"].astype(float)
    return value > value.shift(LIQUIDITY_DAYS)


def rsi2(close: pd.Series) -> pd.Series:
    """The 2-day relative strength index with Wilder smoothing (100 when there are gains and no losses)."""
    change = close.diff()
    gain = change.clip(lower=0.0).ewm(alpha=0.5, adjust=False).mean()
    loss = (-change.clip(upper=0.0)).ewm(alpha=0.5, adjust=False).mean()
    with np.errstate(divide="ignore", invalid="ignore"):
        strength = gain / loss
    return 100.0 - 100.0 / (1.0 + strength)


def dip_state(close: pd.Series) -> pd.Series:
    """Long after a dip (RSI2 below 10) inside an uptrend (above the 200-day mean); out when RSI2 passes 70 or
    the uptrend ends."""
    rsi, trend = rsi2(close).to_numpy(), sma_trend(close, 200).to_numpy()
    state, out = 0.0, np.zeros(len(close))
    for i in range(len(close)):
        if state == 0.0 and trend[i] == 1.0 and rsi[i] < 10:
            state = 1.0
        elif state == 1.0 and (rsi[i] > 70 or trend[i] != 1.0):
            state = 0.0
        out[i] = state
    return pd.Series(out, index=close.index)


def strength_weights(btc_close: pd.Series, eth_close: pd.Series) -> pd.Series:
    """Weight of BTC in the rotation agent, decided at each close: 1 if BTC has the higher 90-day return."""
    both = pd.DataFrame({"btc": btc_close, "eth": eth_close}).dropna()
    ahead = both["btc"].pct_change(STRENGTH_DAYS) > both["eth"].pct_change(STRENGTH_DAYS)
    return ahead.astype(float).where(both["btc"].pct_change(STRENGTH_DAYS).notna(), 0.5)


def rotation_leg(btc: pd.DataFrame, eth: pd.DataFrame, costs: Costs) -> Leg:
    """All capital in whichever coin is stronger, in that coin's own averaged-window trend rule."""
    legs = {"btc": run_leg(btc, ensemble_rule, costs), "eth": run_leg(eth, ensemble_rule, costs)}
    idx = legs["btc"].returns.index.intersection(legs["eth"].returns.index)
    closes = {
        k: f.sort_values(EVENT_TIME).set_index(EVENT_TIME)["close"] for k, f in (("btc", btc), ("eth", eth))
    }
    w_btc = strength_weights(closes["btc"], closes["eth"]).reindex(idx).shift(1).fillna(0.5)
    w = {"btc": w_btc, "eth": 1.0 - w_btc}
    held = {k: leg.held.reindex(idx) for k, leg in legs.items()}
    returns = sum(w[k] * leg.returns.reindex(idx) for k, leg in legs.items())
    switching = sum(w[k].diff().abs().fillna(0.0) * held[k] for k in legs) * SWITCH_COST
    return Leg(returns - switching, sum(w[k] * held[k] for k in legs))


def flag_leg(frame: pd.DataFrame, flag_on_bars: Callable[[pd.DatetimeIndex], pd.Series], costs: Costs) -> Leg:
    """Volatility-targeted long while a market-wide flag (known at the bar's start) is on."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    flag = flag_on_bars(pd.DatetimeIndex(bars[EVENT_TIME])).to_numpy()
    position = pd.Series(flag, index=bars.index) * exposure(base_sigma(bars["close"]))
    return leg_from_position(bars, position, costs)


def dip_leg(frame: pd.DataFrame, costs: Costs) -> Leg:
    """The dip-buying agent on one coin."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    return leg_from_position(bars, dip_state(bars["close"]) * exposure(base_sigma(bars["close"])), costs)


def build_legs(
    btc: pd.DataFrame, eth: pd.DataFrame, nasdaq: pd.DataFrame, supply: pd.DataFrame, costs: Costs = COSTS
) -> dict[str, Leg]:
    """The candidate and the four agents as legs on their common dates from 2018-01-01."""

    def macro(dates: pd.DatetimeIndex) -> pd.Series:
        """The macro filter's flag known on each date."""
        return known_indicator(dates, nasdaq.sort_values(EVENT_TIME), macro_flag(nasdaq))

    def stable(dates: pd.DatetimeIndex) -> pd.Series:
        """The stablecoin-liquidity filter's flag known on each date."""
        return known_indicator(dates, supply.sort_values(EVENT_TIME), liquidity_flag(supply))

    legs = {
        CANDIDATE: average(run_leg(btc, ensemble_rule, costs), run_leg(eth, ensemble_rule, costs)),
        "rotation": rotation_leg(btc, eth, costs),
        "macro-riskon": average(flag_leg(btc, macro, costs), flag_leg(eth, macro, costs)),
        "liquidity": average(flag_leg(btc, stable, costs), flag_leg(eth, stable, costs)),
        "dip-buy": average(dip_leg(btc, costs), dip_leg(eth, costs)),
    }
    common = legs[CANDIDATE].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= START]
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in legs.items()}


class Entry(NamedTuple):
    """Whether an agent earns a place in the ensemble."""

    name: str
    dsr: float
    corr: float
    joins: bool


def entry_tests(
    returns: pd.DataFrame, names: tuple[str, ...] = AGENTS, n_trials: int = N_TRIALS
) -> list[Entry]:
    """The pre-registered entry rule for every agent."""
    variance = max(float(np.var([sharpe(returns[c]) for c in returns], ddof=1)), 1.0 / len(returns))
    out = []
    for name in names:
        dsr = deflated_sharpe(returns[name], n_trials, variance)
        corr = float(returns[name].corr(returns[CANDIDATE]))
        out.append(Entry(name, dsr, corr, dsr >= MIN_DSR and corr <= MAX_CORR))
    return out


def stats_row(name: str, returns: pd.Series) -> list[object]:
    """Sharpe, volatility, maximum drawdown and CAGR."""
    return [
        name,
        annualized_sharpe(returns, PER_YEAR),
        annual_vol(returns),
        max_drawdown(returns),
        cagr(returns),
    ]


def scaled_row(legs: dict[str, Leg], members: list[str]) -> list[object]:
    """The candidate scaled down to the ensemble's average exposure (approximately: costs scale with it)."""
    mixed = equal_mix([legs[m] for m in members])
    factor = float(mixed.held.mean() / legs[CANDIDATE].held.mean())
    return stats_row(
        f"{CANDIDATE} scaled to the ensemble's average exposure ({factor:.2f}x)",
        legs[CANDIDATE].returns * factor,
    )


def decision_text(entries: list[Entry], ensemble_verdicts: list) -> str:
    """The pre-registered outcome in words."""
    joined = [e.name for e in entries if e.joins]
    if not joined:
        return "**No agent earns a place, so no ensemble is built.** Nothing changes."
    members = ", ".join(f"`{n}`" for n in joined)
    verdict = ensemble_verdicts[0]
    if verdict.verdict.qualifies:
        outcome = "meets the replacement rule"
    elif verdict.risk_reducer:
        outcome = "meets the risk-reducer rule"
    else:
        outcome = "meets neither rule, so nothing changes"
    return f"**Joined the ensemble: {members}. The ensemble {outcome}.**"


class Study(NamedTuple):
    """What differs between batches of agents: names, trial count and where the plan is written down."""

    title: str
    command: str
    prereg: str
    agents: tuple[str, ...]
    n_trials: int


FIRST = Study(
    "Ensemble study: four new signal agents",
    "ensemble",
    "docs/research/preregistration-ensemble.md",
    AGENTS,
    N_TRIALS,
)


def render_study(study: Study, legs: dict[str, Leg]) -> str:
    """The pre-registered report for one batch of agents on the given legs."""
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    entries = entry_tests(returns, study.agents, study.n_trials)
    members = [CANDIDATE, *[e.name for e in entries if e.joins]]
    sections = [
        f"# {study.title}",
        f"Generated by `lab research {study.command}`. Pre-registered in `{study.prereg}` "
        f"before any agent was run. {len(returns)} daily bars, {returns.index.min():%Y-%m-%d} to "
        f"{returns.index.max():%Y-%m-%d}, the same dates for every row. 10 bps per side. The 2025+ holdout "
        "is not read. The agents are research rules with a daily position of their own, not trained agents.",
    ]
    verdicts = []
    if len(members) > 1:
        returns[ENSEMBLE] = equal_mix([legs[m] for m in members]).returns
        verdicts = judge_all(returns[[CANDIDATE, ENSEMBLE]], (ENSEMBLE,), study.n_trials)
    sections += [
        decision_text(entries, verdicts),
        "## Headline numbers",
        markdown_table(
            ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
            [stats_row(c, returns[c]) for c in returns],
        ),
        f"## Who earns a place (DSR at {study.n_trials} trials at least 0.75, correlation with the candidate "
        "at most 0.85)",
        markdown_table(
            ["agent", "DSR", "correlation with candidate", "joins"],
            [[e.name, e.dsr, e.corr, e.joins] for e in entries],
        ),
    ]
    if verdicts:
        v = verdicts[0]
        sections += [
            "## The ensemble against the candidate",
            markdown_table(
                [
                    "P(Sharpe > candidate)",
                    "drawdown no larger",
                    "DSR",
                    "vol ratio",
                    "replaces",
                    "risk reducer",
                ],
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
            "## Diagnostic: is a risk reducer more than simply holding less?",
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [scaled_row(legs, members), stats_row(ENSEMBLE, returns[ENSEMBLE])],
            ),
        ]
    everything = equal_mix(list(legs.values()))
    sections += [
        f"## Descriptive only, not a decision input: the candidate and all {len(study.agents)} agents, mixed",
        markdown_table(
            ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
            [stats_row("all, equal weight", everything.returns), stats_row(CANDIDATE, returns[CANDIDATE])],
        ),
        "This mixes every agent without selecting any, to show what diversification alone would have done; "
        "the entry rule above, written before the run, is what decides membership.",
        "## Sharpe by calendar year",
        markdown_table(["year", *returns.columns], yearly_rows(returns)),
    ]
    return "\n\n".join(sections)


def ensemble_report(store: Store, _args: argparse.Namespace) -> str:
    """All four agents and the ensemble on pre-2025 daily bars."""
    frames = {}
    for key, dataset in (("btc", DAILY), ("eth", ETH_DAILY)):
        frames[key] = training(store.read(dataset))
        frames[key][EVENT_TIME] = pd.to_datetime(frames[key][EVENT_TIME])
    nasdaq, supply = training(store.read(MACRO_DATASET)), training(store.read(STABLE_DATASET))
    return render_study(FIRST, build_legs(frames["btc"], frames["eth"], nasdaq, supply))
