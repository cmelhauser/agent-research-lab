"""Second batch of signal agents: market-wide filters (VIX, dollar, financial conditions) and a squeeze.

Pre-registered in docs/research/preregistration-ensemble-two.md before any agent was run. Same entry rule and
ensemble decision as the first batch (lab/research/ensemble.py); pre-2025 data from 2019-06-01.
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY
from lab.research.ensemble import (
    COSTS,
    Study,
    flag_leg,
    known_indicator,
    leg_from_position,
    render_study,
)
from lab.research.improve import Leg, average, run_leg
from lab.research.moments import base_sigma, exposure
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule
from lab.research.split import training

START = pd.Timestamp("2019-06-01", tz="UTC")
AGENTS = ("vix-calm", "dollar-weak", "nfci-easing", "squeeze-breakout")
N_TRIALS = 36  # the thirty-one already counted, four agents, and the ensemble
SECOND = Study(
    "Ensemble study, second batch: market-wide filters and a squeeze breakout",
    "ensemble-two",
    "docs/research/preregistration-ensemble-two.md",
    AGENTS,
    N_TRIALS,
)
FILTERS = {
    "vix-calm": ("fred/VIXCLS", 100),
    "dollar-weak": ("fred/DTWEXBGS", 100),
    "nfci-easing": ("fred/NFCI", 52),
}
BAND_DAYS, SQUEEZE_DAYS, SQUEEZE_QUANTILE, SQUEEZE_WINDOW = 20, 5, 0.2, 120


def below_average(series: pd.DataFrame, window: int) -> pd.Series:
    """True while the series is below its own trailing average (observations, not calendar days)."""
    value = series.sort_values(EVENT_TIME)["value"].astype(float)
    return value < value.rolling(window).mean()


def squeeze_state(close: pd.Series) -> pd.Series:
    """Long after a close above the upper Bollinger band within five days of a squeeze (bandwidth in its
    lowest 20% over 120 days); out when the close falls below the 20-day mean."""
    mean, spread = close.rolling(BAND_DAYS).mean(), close.rolling(BAND_DAYS).std()
    width = 4 * spread / mean
    squeeze = width <= width.rolling(SQUEEZE_WINDOW).quantile(SQUEEZE_QUANTILE)
    recent = squeeze.shift(1).rolling(SQUEEZE_DAYS).max().fillna(0.0) > 0
    above, upper, level = close.to_numpy(), (mean + 2 * spread).to_numpy(), mean.to_numpy()
    state, out = 0.0, np.zeros(len(close))
    for i in range(len(close)):
        if state == 0.0 and recent.iloc[i] and above[i] > upper[i]:
            state = 1.0
        elif state == 1.0 and above[i] < level[i]:
            state = 0.0
        out[i] = state
    return pd.Series(out, index=close.index)


def squeeze_leg(frame: pd.DataFrame, costs: Costs) -> Leg:
    """The squeeze-breakout agent on one coin."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    position = squeeze_state(bars["close"]) * exposure(base_sigma(bars["close"]))
    return leg_from_position(bars, position, costs)


def filter_leg(btc: pd.DataFrame, eth: pd.DataFrame, series: pd.DataFrame, window: int, costs: Costs) -> Leg:
    """A volatility-targeted long on both coins while a market-wide series is below its own average."""
    ordered = series.sort_values(EVENT_TIME)
    flag = below_average(series, window)

    def known(dates: pd.DatetimeIndex) -> pd.Series:
        """The filter's flag known on each date."""
        return known_indicator(dates, ordered, flag)

    return average(flag_leg(btc, known, costs), flag_leg(eth, known, costs))


def build_legs(
    btc: pd.DataFrame, eth: pd.DataFrame, series: dict[str, pd.DataFrame], costs: Costs = COSTS
) -> dict[str, Leg]:
    """The candidate and the four agents as legs on their common dates from 2019-06-01."""
    legs = {CANDIDATE: average(run_leg(btc, ensemble_rule, costs), run_leg(eth, ensemble_rule, costs))}
    for name, (dataset, window) in FILTERS.items():
        legs[name] = filter_leg(btc, eth, series[dataset], window, costs)
    legs["squeeze-breakout"] = average(squeeze_leg(btc, costs), squeeze_leg(eth, costs))
    common = legs[CANDIDATE].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= START]
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in legs.items()}


def ensemble_two_report(store: Store, _args: argparse.Namespace) -> str:
    """The second batch of agents on pre-2025 daily bars."""
    frames = {}
    for key, dataset in (("btc", DAILY), ("eth", ETH_DAILY)):
        frames[key] = training(store.read(dataset))
        frames[key][EVENT_TIME] = pd.to_datetime(frames[key][EVENT_TIME])
    series = {dataset: training(store.read(dataset)) for dataset, _ in FILTERS.values()}
    return render_study(SECOND, build_legs(frames["btc"], frames["eth"], series))
