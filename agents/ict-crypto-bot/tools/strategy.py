"""Volatility-targeted trend following from ICT market structure.

Market structure (break of structure / market structure shift) gives a
causal, discrete trend read: +1 after a bullish break, -1 after a bearish
one, 0 before either has happened yet. The position follows that trend
(held until it flips, rather than decayed after a fixed number of bars),
sized inversely to recent volatility -- ATR as a fraction of price -- so
a unit of exposure always risks roughly the same amount. Calmer regimes
get closer to full size; turbulent ones get scaled back automatically,
which caps drawdown without needing to time entries or exits.
"""

import numpy as np
import pandas as pd

from lab.features.ict import ict_features

TARGET_VOL = 0.0015  # ATR-as-fraction-of-price behind one unit of exposure


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    features = ict_features(bars)
    trend = features["trend"].replace(0, np.nan).ffill().fillna(0.0)
    vol = features["atr"] / bars["close"]
    scale = (TARGET_VOL / vol).clip(upper=1.0).fillna(0.0)
    return (trend * scale).clip(-1.0, 1.0).astype(float)
