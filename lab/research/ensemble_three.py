"""Third batch of signal agents: macro filters, USDC liquidity, the GBTC premium and XRP.

Pre-registered in docs/research/preregistration-ensemble-three.md before any agent was run. Same entry rule
and ensemble decision as the earlier batches; pre-2025 data from 2019-06-01.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

import pandas as pd

from lab.backtest.engine import Costs
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.basket import equal_mix
from lab.research.classical import DAILY
from lab.research.ensemble import (
    COSTS,
    Study,
    flag_leg,
    known_indicator,
    liquidity_flag,
    macro_flag,
    render_study,
)
from lab.research.ensemble_two import START, below_average
from lab.research.improve import Leg, average, run_leg
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule
from lab.research.split import training

AGENTS = (
    "real-yield-falling",
    "fed-liquidity",
    "m2-accelerating",
    "curve-steepening",
    "nasdaq-trend",
    "usdc-growing",
    "usdc-share",
    "gbtc-premium",
    "xrp-trend",
    "three-coin",
)
N_TRIALS = 51  # the forty already counted, ten agents, and the ensemble
THIRD = Study(
    "Ensemble study, third batch: macro filters, USDC liquidity, the GBTC premium and XRP",
    "ensemble-three",
    "docs/research/preregistration-ensemble-three.md",
    AGENTS,
    N_TRIALS,
)
XRP_DAILY = "binance/spot/klines/XRPUSDT/1d"
USDC = "defillama/stablecoins/usdc"
TOTAL = "defillama/stablecoins/total"
GBTC = "yahoo/daily/GBTC"
MACRO = ("fred/DFII10", "fred/WALCL", "fred/M2SL", "fred/DGS10", "fred/DGS2", "fred/NASDAQCOM")
DATASETS = (*MACRO, USDC, TOTAL, GBTC)
AVERAGE_DAYS, FED_DAYS, M2_MONTHS, SHARE_DAYS = 100, 26, 12, 100


def ordered(frame: pd.DataFrame, column: str = "value") -> pd.DataFrame:
    """The observations in time order with one float `value` column (and `available_at`)."""
    out = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    return pd.DataFrame(
        {EVENT_TIME: out[EVENT_TIME], AVAILABLE_AT: out[AVAILABLE_AT], "value": out[column].astype(float)}
    )


def pair(
    top: pd.DataFrame, top_column: str, bottom: pd.DataFrame, bottom_column: str, op: str
) -> pd.DataFrame:
    """Two series on their common dates combined by `op` ('-' or '/'), usable once both are available."""
    merged = ordered(top, top_column).merge(
        ordered(bottom, bottom_column), on=EVENT_TIME, suffixes=("_a", "_b")
    )
    value = merged["value_a"] - merged["value_b"] if op == "-" else merged["value_a"] / merged["value_b"]
    availability = merged[[f"{AVAILABLE_AT}_a", f"{AVAILABLE_AT}_b"]].max(axis=1)
    return pd.DataFrame({EVENT_TIME: merged[EVENT_TIME], AVAILABLE_AT: availability, "value": value})


def above_average(series: pd.DataFrame, window: int) -> pd.Series:
    """True while the series is above its own trailing average (observations, not calendar days)."""
    value = ordered(series)["value"]
    return value > value.rolling(window).mean()


def accelerating(series: pd.DataFrame) -> pd.Series:
    """True while the 12-observation growth rate is above its own 12-observation average."""
    growth = ordered(series)["value"].pct_change(M2_MONTHS)
    return growth > growth.rolling(M2_MONTHS).mean()


def signal_table(
    inputs: dict[str, pd.DataFrame], btc: pd.DataFrame, names: tuple[str, ...] = AGENTS
) -> dict[str, tuple[pd.DataFrame, pd.Series]]:
    """The observations (with availability) and flag of each requested filter agent."""

    def frame(dataset: str) -> pd.DataFrame:
        """The stored frame of one input dataset."""
        return inputs[dataset]

    builders: dict[str, Callable[[], tuple[pd.DataFrame, pd.Series]]] = {
        "real-yield-falling": lambda: (
            ordered(frame("fred/DFII10")),
            below_average(frame("fred/DFII10"), AVERAGE_DAYS),
        ),
        "fed-liquidity": lambda: (
            ordered(frame("fred/WALCL")),
            above_average(frame("fred/WALCL"), FED_DAYS),
        ),
        "m2-accelerating": lambda: (ordered(frame("fred/M2SL")), accelerating(frame("fred/M2SL"))),
        "curve-steepening": lambda: with_flag(
            pair(frame("fred/DGS10"), "value", frame("fred/DGS2"), "value", "-"), AVERAGE_DAYS
        ),
        "nasdaq-trend": lambda: (ordered(frame("fred/NASDAQCOM")), macro_flag(frame("fred/NASDAQCOM"))),
        "usdc-growing": lambda: (ordered(frame(USDC), "supply_usd"), liquidity_flag(frame(USDC))),
        "usdc-share": lambda: with_flag(
            pair(frame(USDC), "supply_usd", frame(TOTAL), "supply_usd", "/"), SHARE_DAYS
        ),
        "gbtc-premium": lambda: with_flag(pair(frame(GBTC), "adjclose", btc, "close", "/"), AVERAGE_DAYS),
    }
    return {name: builders[name]() for name in names if name in builders}


def with_flag(series: pd.DataFrame, window: int) -> tuple[pd.DataFrame, pd.Series]:
    """A derived series and its above-own-average flag."""
    return series, above_average(series, window)


def filtered_leg(
    btc: pd.DataFrame, eth: pd.DataFrame, series: pd.DataFrame, flag: pd.Series, costs: Costs
) -> Leg:
    """A volatility-targeted long on both coins while a flag (known at each bar's start) is on."""

    def known(dates: pd.DatetimeIndex) -> pd.Series:
        """The filter's flag known on each date."""
        return known_indicator(dates, series, flag)

    return average(flag_leg(btc, known, costs), flag_leg(eth, known, costs))


def build_legs(
    btc: pd.DataFrame,
    eth: pd.DataFrame,
    xrp: pd.DataFrame | None,
    inputs: dict[str, pd.DataFrame],
    names: tuple[str, ...] = AGENTS,
) -> dict[str, Leg]:
    """The candidate and the requested agents as legs on their common dates from 2019-06-01.

    `xrp` may be None when no XRP agent is requested.
    """
    on_btc, on_eth = run_leg(btc, ensemble_rule, COSTS), run_leg(eth, ensemble_rule, COSTS)
    legs = {CANDIDATE: average(on_btc, on_eth)}
    for name, (series, flag) in signal_table(inputs, btc, names).items():
        legs[name] = filtered_leg(btc, eth, series, flag, COSTS)
    if xrp is not None:
        on_xrp = run_leg(xrp, ensemble_rule, COSTS)
        extra = {"xrp-trend": on_xrp, "three-coin": equal_mix([on_btc, on_eth, on_xrp])}
        legs.update({name: leg for name, leg in extra.items() if name in names})
    common = legs[CANDIDATE].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= START]
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in legs.items()}


def load(
    store: Store, cut: Callable | None = None
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    """BTC, ETH and XRP bars and the filter inputs, cut with `cut` (pre-2025 by default)."""
    cut = cut or training
    btc, eth, xrp = (cut(store.read(dataset)) for dataset in (DAILY, ETH_DAILY, XRP_DAILY))
    for frame in (btc, eth, xrp):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    return btc, eth, xrp, {dataset: cut(store.read(dataset)) for dataset in DATASETS}


def ensemble_three_report(store: Store, _args: argparse.Namespace) -> str:
    """The third batch of agents on pre-2025 daily bars."""
    btc, eth, xrp, inputs = load(store)
    return render_study(THIRD, build_legs(btc, eth, xrp, inputs))
