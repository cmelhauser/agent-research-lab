"""Baseline for swarm-complement: long while BTC is above its 200-bar (about 33-day) average.

Positions are sized by volatility.

This is deliberately the simplest trend rule, so it starts highly correlated with the swarm's trend agents and
earns little in a volatile downtrend. The builder's job is to change that: keep what helps, and aim at the
markets the swarm lacks an answer for (see dev/README.md).
"""

import pandas as pd

WINDOW = 200
TARGET_VOL = 0.5
BARS_PER_YEAR = 6 * 365


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position in [0, 1] per bar, decided at that bar's close."""
    close = bars["close"].astype(float)
    trend = (close > close.rolling(WINDOW).mean()).astype(float)
    vol = close.pct_change().rolling(60).std() * (BARS_PER_YEAR**0.5)
    size = (TARGET_VOL / vol).clip(upper=1.0).fillna(0.0)
    return (trend * size).clip(0.0, 1.0)
