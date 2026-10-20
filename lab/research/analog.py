"""The analog agents: predict from the most similar past situations.

Pre-registered in docs/research/preregistration-analog.md before any result was computed (trials 70 and 71,
the possible ensemble 72). The feature is the shape of the last W returns (each window divided by its own
standard deviation); the library is every earlier window whose forward H-bar return is already known; the
prediction is the mean standardised forward return of the K nearest windows. The position is long, with the
candidate's volatility-target exposure, while the prediction is positive. Pre-2025 data only.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data.store import EVENT_TIME, Store
from lab.research.basket import equal_mix
from lab.research.classical import DAILY
from lab.research.ensemble import COSTS, Study, leg_from_position, render_study
from lab.research.improve import Leg, average, run_leg
from lab.research.moments import base_sigma, exposure
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule
from lab.research.split import training

AGENTS = ("analog-daily", "analog-hourly")
N_TRIALS = (
    72  # 57 used, 3 reserved for P7, the 4 altcoin agents, the altcoin ensemble slot, 2 analogs, 1 ensemble
)
START = pd.Timestamp("2019-06-01", tz="UTC")
HOURLY = {"BTC-USD": "binance/spot/klines/BTCUSDT/1h", "ETH-USD": "binance/spot/klines/ETHUSDT/1h"}
CHUNK = 256


class Spec(NamedTuple):
    """The fixed parameters of one analog variant."""

    window: int
    horizon: int
    neighbours: int
    min_library: int


DAILY_SPEC = Spec(20, 5, 30, 500)
HOURLY_SPEC = Spec(72, 24, 100, 5000)


def windows(returns: np.ndarray, spec: Spec) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Shape features, standardised forward returns and the window-end index of each window.

    Window k ends at return index `ends[k]` and holds returns `ends[k] - window + 1 .. ends[k]`; windows with
    a missing return are dropped. The forward target is NaN where fewer than H later returns exist.
    """
    n, w, h = len(returns), spec.window, spec.horizon
    ends = np.arange(w, n)
    block = np.lib.stride_tricks.sliding_window_view(returns, w)[1 : n - w + 1]  # windows ending at w..n-1
    ok = ~np.isnan(block).any(axis=1)
    scale = block.std(axis=1, ddof=1)
    ok &= scale > 0
    ends, block, scale = ends[ok], block[ok], scale[ok]
    cumulative = np.concatenate([[0.0], np.nancumsum(np.nan_to_num(returns))])
    after = ends + h
    forward = np.where(after < n, cumulative[np.minimum(after, n - 1) + 1] - cumulative[ends + 1], np.nan)
    return block / scale[:, None], forward / scale, ends


def chunk_means(book: tuple, ids: np.ndarray, usable: tuple, spec: Spec) -> np.ndarray:
    """The mean standardised forward return of the K nearest usable windows for one chunk of queries.

    `book` is (features, squared norms, targets, window ends); `usable` is (slots, window rows) of the
    queries that are themselves windows. A window ending at j is allowed only if j + H <= the query.
    """
    features, squared, target, ends = book
    slots, rows = usable
    distance = squared[rows][:, None] + squared[None, :] - 2.0 * features[rows] @ features.T
    allowed = ends[None, :] + spec.horizon <= ids[slots][:, None]
    distance = np.where(allowed & ~np.isnan(target)[None, :], distance, np.inf)
    nearest = np.argpartition(distance, spec.neighbours, axis=1)[:, : spec.neighbours]
    picked = np.take_along_axis(distance, nearest, axis=1)
    mean = np.where(np.isfinite(picked), target[nearest], np.nan).mean(axis=1)
    return np.where(allowed.sum(axis=1) >= spec.min_library, mean, np.nan)


def predictions(returns: np.ndarray, queries: np.ndarray, spec: Spec) -> np.ndarray:
    """The analog prediction at each query return index (NaN while the library is too small).

    A window ending at j is usable at query i only if j + H <= i, so nothing after i is ever seen.
    """
    features, target, ends = windows(returns, spec)
    book = (features, (features**2).sum(axis=1), target, ends)
    row_of = {int(e): k for k, e in enumerate(ends)}
    out = np.full(len(queries), np.nan)
    for start in range(0, len(queries), CHUNK):
        ids = queries[start : start + CHUNK]
        pairs = [(a, row_of[int(i)]) for a, i in enumerate(ids) if int(i) in row_of]
        if pairs:
            slots, rows = (np.array(part) for part in zip(*pairs, strict=True))
            out[start + slots] = chunk_means(book, ids, (slots, rows), spec)
    return out


def daily_prediction(bars: pd.DataFrame) -> pd.Series:
    """The daily-variant prediction for every bar, decided at that bar's close."""
    close = bars["close"].astype(float).to_numpy()
    returns = np.diff(np.log(close), prepend=np.nan)
    guess = predictions(returns, np.arange(len(close)), DAILY_SPEC)
    return pd.Series(guess, index=bars.index)


def hourly_prediction(bars: pd.DataFrame, hourly: pd.DataFrame) -> pd.Series:
    """The hourly-variant prediction for every daily bar, from the last 72 hours before that bar's close."""
    hours = hourly.sort_values(EVENT_TIME).reset_index(drop=True)
    close = hours["close"].astype(float).to_numpy()
    returns = np.diff(np.log(close), prepend=np.nan)
    closes_at = pd.DatetimeIndex(bars[EVENT_TIME]) + pd.Timedelta(days=1)
    stamps = pd.DatetimeIndex(hours[EVENT_TIME])
    last = np.searchsorted(stamps.to_numpy(), closes_at.to_numpy(), side="left") - 1
    guess = predictions(returns, np.maximum(last, 0), HOURLY_SPEC)
    guess[(last < 0) | (stamps[np.maximum(last, 0)] < closes_at - pd.Timedelta(hours=2))] = np.nan
    return pd.Series(guess, index=bars.index)


def analog_leg(bars: pd.DataFrame, prediction: pd.Series, costs: Costs) -> Leg:
    """Long with the volatility-target exposure while the prediction is positive."""
    frame = bars.sort_values(EVENT_TIME).reset_index(drop=True)
    flag = (prediction.reset_index(drop=True) > 0).astype(float)
    return leg_from_position(frame, flag * exposure(base_sigma(frame["close"])), costs)


def build_legs(
    daily: dict[str, pd.DataFrame], hourly: dict[str, pd.DataFrame], costs: Costs = COSTS
) -> dict[str, Leg]:
    """The candidate and both analog agents (BTC and ETH, half each) on their common dates from 2019-06-01."""
    frames = {c: f.sort_values(EVENT_TIME).reset_index(drop=True) for c, f in daily.items()}
    legs = {
        CANDIDATE: average(*(run_leg(f, ensemble_rule, costs) for f in frames.values())),
        "analog-daily": average(*(analog_leg(f, daily_prediction(f), costs) for f in frames.values())),
        "analog-hourly": average(
            *(analog_leg(f, hourly_prediction(f, hourly[c]), costs) for c, f in frames.items())
        ),
    }
    common = legs[CANDIDATE].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= START]
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in legs.items()}


STUDY = Study(
    "Analog study: predicting from the most similar past windows",
    "analog",
    "docs/research/preregistration-analog.md",
    AGENTS,
    N_TRIALS,
)


def load(
    store: Store, cut: Callable | None = None
) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """Daily bars and hourly bars of BTC and ETH, cut with `cut` (pre-2025 by default)."""
    cut = cut or training
    daily = {"BTC-USD": cut(store.read(DAILY)), "ETH-USD": cut(store.read(ETH_DAILY))}
    hourly = {coin: cut(store.read(dataset)) for coin, dataset in HOURLY.items()}
    for frame in (*daily.values(), *hourly.values()):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    return daily, hourly


def analog_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    daily, hourly = load(store)
    legs = build_legs(daily, hourly)
    text = render_study(STUDY, legs)
    both = equal_mix([legs["analog-daily"], legs["analog-hourly"]])
    sharpe = both.returns.mean() / both.returns.std() * 365**0.5
    note = (
        "## Descriptive: the two analog agents mixed\n\n"
        f"Sharpe of the equal mix, not a decision input: {sharpe:.3f}."
    )
    return text + "\n\n" + note
