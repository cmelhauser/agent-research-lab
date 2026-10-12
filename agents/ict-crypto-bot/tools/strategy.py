"""Baseline strategy: follow every break of structure for 12 bars."""

import pandas as pd

from lab.features.ict import ict_features

HOLD = 12


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    features = ict_features(bars)
    signal = features["bos_up"].astype(int) - features["bos_down"].astype(int)
    held = signal.replace(0, float("nan")).ffill(limit=HOLD - 1).fillna(0.0)
    return held.astype(float)
