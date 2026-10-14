"""Timeframe scan: which bar size carries the strongest ICT signal?

Every timeframe is measured the same way, on training data only: the
information coefficient of each directional signal against the log return over
the next `h` bars, and the mean return earned in the signalled direction, net
of an assumed round-trip cost. All tests are corrected together for false
discoveries, because trying five timeframes, nine signals and three horizons is
itself a search (the trial count is reported).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.errors import DataError
from lab.features.ict import DEFAULT_PARAMS, IctParams, ict_features
from lab.research.signals import direction_signals
from lab.research.split import training
from lab.research.stats import ALPHA, benjamini_hochberg, directional_edge, information_coefficient

NATIVE = {"5m": "5m", "15m": "15m", "1h": "1h"}
RESAMPLED = {"4h": "4h", "1d": "1D"}
TIMEFRAMES = ("5m", "15m", "1h", "4h", "1d")
HORIZONS = (1, 4, 12)
SOURCE = "binance/spot/klines/BTCUSDT/{}"
OHLC = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}


def resample_bars(bars: pd.DataFrame, rule: str, base: pd.Timedelta) -> pd.DataFrame:
    """Aggregate bars into `rule`-sized bars; incomplete groups are dropped.

    A group's `available_at` is its last constituent's, so it is never known
    earlier than its final bar closed.
    """
    size = pd.Timedelta(rule)
    expected = int(size / base)
    group = bars[EVENT_TIME].dt.floor(rule)
    grouped = bars.groupby(group)
    out = grouped.agg(**{name: (name, how) for name, how in OHLC.items()})
    out[AVAILABLE_AT] = grouped[AVAILABLE_AT].max()
    complete = grouped.size() == expected
    out = out[complete].rename_axis(EVENT_TIME).reset_index()
    return out[[EVENT_TIME, AVAILABLE_AT, *OHLC]]


def load_bars(store: Store, timeframe: str) -> pd.DataFrame:
    """Binance spot BTCUSDT bars at `timeframe`, resampled from hourly where not native."""
    if timeframe in NATIVE:
        return store.read(SOURCE.format(NATIVE[timeframe]))
    if timeframe in RESAMPLED:
        return resample_bars(store.read(SOURCE.format("1h")), RESAMPLED[timeframe], pd.Timedelta("1h"))
    raise DataError(f"unknown timeframe {timeframe!r}; choose from {', '.join(TIMEFRAMES)}")


def forward_log_return(close: pd.Series, horizon: int) -> pd.Series:
    """log(close[i + horizon] / close[i]); NaN where the future bar doesn't exist."""
    return np.log(close.shift(-horizon) / close)


def scan_timeframe(
    bars: pd.DataFrame, timeframe: str, cost_bps: float, params: IctParams = DEFAULT_PARAMS
) -> pd.DataFrame:
    """Measure every signal at every horizon on one timeframe's training bars."""
    bars = training(bars)
    signals = direction_signals(ict_features(bars, params), bars["close"])
    rows = []
    for horizon in HORIZONS:
        forward = forward_log_return(bars["close"], horizon)
        for name in signals:
            ic = information_coefficient(signals[name], forward, horizon)
            edge = directional_edge(signals[name], forward)
            rows.append(
                {
                    "timeframe": timeframe,
                    "signal": name,
                    "horizon": horizon,
                    "events": edge.events,
                    "ic": ic.ic,
                    "p": ic.p_value,
                    "edge_bps": edge.mean_bps,
                    "net_bps": edge.mean_bps - cost_bps if edge.events else 0.0,
                    "hit_rate": edge.hit_rate,
                }
            )
    return pd.DataFrame(rows)


def scan(store: Store, timeframes: tuple[str, ...], cost_bps: float) -> pd.DataFrame:
    """All timeframes together, with FDR-adjusted q-values across every test."""
    table = pd.concat(
        [scan_timeframe(load_bars(store, tf), tf, cost_bps) for tf in timeframes], ignore_index=True
    )
    table["q"] = benjamini_hochberg(table["p"].tolist())
    return table


def summarize(table: pd.DataFrame) -> pd.DataFrame:
    """One row per timeframe: tests surviving correction, and the best net edge among those.

    A large edge on a signal that is not statistically significant is noise, so
    only tests with q below `ALPHA` are eligible for "best".
    """
    rows = []
    for timeframe, part in table.groupby("timeframe", sort=False):
        survivors = part[part["q"] < ALPHA]
        best = survivors.loc[survivors["net_bps"].idxmax()] if len(survivors) else None
        rows.append(
            {
                "timeframe": timeframe,
                "tests": len(part),
                "significant": len(survivors),
                "max_abs_ic": float(part["ic"].abs().max()),
                "best_net_bps": float("nan") if best is None else float(best["net_bps"]),
                "best": "none" if best is None else f"{best['signal']} h={int(best['horizon'])}",
            }
        )
    return pd.DataFrame(rows)
