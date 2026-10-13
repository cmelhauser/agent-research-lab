"""Helpers shared by the signal families (perpetual-market, on-chain): causal z-scores and triggers."""

from __future__ import annotations

import numpy as np
import pandas as pd

WINDOW = 540  # three months of 4-hour bars: the lookback for z-scores
MIN_PERIODS = 180


def rolling_z(values: pd.Series, window: int = WINDOW, min_periods: int = MIN_PERIODS) -> pd.Series:
    """How many trailing standard deviations each value sits from its trailing mean (backward only)."""
    roll = values.rolling(window, min_periods=min_periods)
    return (values - roll.mean()) / roll.std().replace(0.0, np.nan)


def trigger(signal: pd.Series, z: float = 1.0) -> pd.Series:
    """+1/-1 where the score is at least `z` in size (ternary scores pass through), else 0."""
    return np.sign(signal).where(signal.abs() >= z, 0.0).fillna(0.0)
