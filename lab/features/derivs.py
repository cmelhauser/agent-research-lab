"""Perpetual-futures features for spot bars: funding, open interest, positioning, basis.

Binance's perpetual market is used for *signals only* (US users can't trade it);
bars and fills stay spot. Every value is joined point in time:

- Funding rates and the 5-minute metrics (open interest, long/short ratios,
  taker flow) come from the latest row available strictly before the bar's
  close (`pit.asof_join`), so each bar sees only what had been published.
- The perpetual price is the perpetual's own bar for the same period, which
  closes at the same moment as the spot bar.

`join_derivatives` adds raw columns to the bars; `derivative_features` turns them
into causal features (rolling statistics only look backwards).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from lab.data.pit import asof_join
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.timeframe import resample_bars

FUNDING = "binance/um/funding/BTCUSDT"
METRICS = "binance/um/metrics/BTCUSDT"
PERP_BARS = "binance/um/klines/BTCUSDT/1h"
METRIC_COLUMNS = (
    "open_interest",
    "top_trader_position_ratio",
    "account_long_short_ratio",
    "taker_buy_sell_ratio",
)
RAW_COLUMNS = ("funding_rate", *METRIC_COLUMNS, "perp_close")
WINDOW = 540  # three months of 4-hour bars: the lookback for z-scores
MIN_PERIODS = 180
DAY = 6  # 4-hour bars per day


def _latest(
    bars: pd.DataFrame, features: pd.DataFrame, columns: tuple[str, ...], prefix: str
) -> pd.DataFrame:
    decisions = bars[[AVAILABLE_AT]].rename(columns={AVAILABLE_AT: "decision"})
    joined = asof_join(decisions, "decision", features[[EVENT_TIME, AVAILABLE_AT, *columns]], prefix)
    out = joined[[f"{prefix}_{c}" for c in columns]]
    out.columns = list(columns)
    return out.set_axis(bars.index)


def join_derivatives(bars: pd.DataFrame, store: Store) -> pd.DataFrame:
    """`bars` with the raw perpetual-market columns attached (NaN where nothing was known yet)."""
    funding = _latest(bars, store.read(FUNDING), ("funding_rate",), "funding")
    raw = store.read(METRICS)
    # Binance's metrics file has runs of zeros during outages; those rows carry no information, so the
    # latest *valid* row is used instead.
    valid = raw[(raw["open_interest"] > 0) & (raw["taker_buy_sell_ratio"] > 0)]
    metrics = _latest(bars, valid, METRIC_COLUMNS, "metrics")
    perp = resample_bars(store.read(PERP_BARS), "4h", pd.Timedelta("1h"))[[EVENT_TIME, "close"]]
    perp = perp.rename(columns={"close": "perp_close"})
    merged = bars[[EVENT_TIME]].merge(perp, on=EVENT_TIME, how="left")["perp_close"].set_axis(bars.index)
    return pd.concat([bars, funding, metrics, merged], axis=1)


def rolling_z(values: pd.Series, window: int = WINDOW, min_periods: int = MIN_PERIODS) -> pd.Series:
    """How many trailing standard deviations each value sits from its trailing mean (backward only)."""
    roll = values.rolling(window, min_periods=min_periods)
    return (values - roll.mean()) / roll.std().replace(0.0, np.nan)


def derivative_features(joined: pd.DataFrame) -> pd.DataFrame:
    """Causal features from the raw columns added by `join_derivatives`."""
    oi_change = joined["open_interest"].pct_change(DAY)
    basis = joined["perp_close"] / joined["close"] - 1.0
    return pd.DataFrame(
        {
            "funding_z": rolling_z(joined["funding_rate"]),
            "oi_change": oi_change,
            "oi_change_z": rolling_z(oi_change),
            "return_day": joined["close"].pct_change(DAY),
            "long_short_z": rolling_z(joined["account_long_short_ratio"]),
            "top_trader_z": rolling_z(joined["top_trader_position_ratio"]),
            "taker_z": rolling_z(joined["taker_buy_sell_ratio"]),
            "basis_z": rolling_z(basis),
        },
        index=joined.index,
    )


FLUSH_Z = -1.5  # open interest falling this many standard deviations below normal counts as a flush


def derivative_signals(features: pd.DataFrame) -> pd.DataFrame:
    """The pre-registered hypotheses as directional scores (positive means bullish).

    Written down before any test was run, with the direction each is expected
    to point; the study reports the measured sign of each, whatever it is.
    """
    day_sign = np.sign(features["return_day"])
    return pd.DataFrame(
        {
            "funding_contrarian": -features["funding_z"],
            "oi_trend": (day_sign * (features["oi_change"] > 0)).where(features["oi_change"].notna()),
            "oi_flush_reversion": (-day_sign * (features["oi_change_z"] < FLUSH_Z)).where(
                features["oi_change_z"].notna()
            ),
            "crowd_contrarian": -features["long_short_z"],
            "smart_follow": features["top_trader_z"] - features["long_short_z"],
            "taker_flow": features["taker_z"],
            "basis_contrarian": -features["basis_z"],
        },
        index=features.index,
    )


def trigger(signal: pd.Series, z: float = 1.0) -> pd.Series:
    """+1/-1 where the score is at least `z` in size (ternary scores pass through), else 0."""
    return np.sign(signal).where(signal.abs() >= z, 0.0).fillna(0.0)
