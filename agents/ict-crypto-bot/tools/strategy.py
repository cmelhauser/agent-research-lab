"""Volatility-targeted trend following from ICT market structure, entered on pullbacks.

Market structure (break of structure / market structure shift) gives a
causal, discrete trend read: +1 after a bullish break, -1 after a bearish
one, 0 before either has happened yet. The position follows that trend
(held until it flips, rather than decayed after a fixed number of bars),
sized inversely to recent volatility -- ATR as a fraction of price -- so
a unit of exposure always risks roughly the same amount. Calmer regimes
get closer to full size; turbulent ones get scaled back automatically,
which caps drawdown without needing to time entries or exits.

The ideal vol-targeted size moves a little almost every bar as ATR
updates, which once meant retrading (and paying cost on) nearly every
bar even though the trend itself changes rarely. A no-trade band only
rebalances when the target moves far enough from the held position to be
a genuine regime shift rather than noise, or whenever the trend flips
direction (always acted on immediately, regardless of band size).

A fresh break of structure is often chased at the worst price of the
move -- exactly what ICT's optimal trade entry (OTE) warns against. Once
a new trend starts, this only takes the full vol-targeted size once
price has pulled back into the 62-79% OTE retracement zone of the leg
that produced the break (a genuine, lower-risk entry), holding a smaller
placeholder size in the meantime so a trend that never pulls back still
isn't missed entirely. The placeholder expires after `OTE_ENTRY_TIMEOUT`
bars -- a trend that's run that long without a pullback gets full size
regardless, since the entry-quality signal has gone stale by then.
"""

import numpy as np
import pandas as pd

from lab.features.ict import ict_features

TARGET_VOL = 0.0015  # ATR-as-fraction-of-price behind one unit of exposure
REBALANCE_BAND = 0.2  # minimum change in target exposure before re-trading
OTE_ENTRY_SCALE = 0.2  # size held on a new trend until it pulls back into its OTE zone
OTE_ENTRY_TIMEOUT = 10  # bars to wait for that pullback before taking full size anyway


def _apply_rebalance_band(target: np.ndarray, band: float) -> np.ndarray:
    """Hold the position fixed until the target moves far enough, or flips sign."""
    held = np.zeros(len(target))
    current = 0.0
    for i, target_i in enumerate(target):
        sign_change = np.sign(target_i) != np.sign(current)
        big_move = abs(target_i - current) >= band
        if sign_change or big_move:
            current = target_i
        held[i] = current
    return held


def _bars_since_flip(trend: np.ndarray) -> np.ndarray:
    """Bars elapsed since `trend` last changed value (0 on the bar it changes)."""
    out = np.zeros(len(trend))
    since = 0
    previous = 0.0
    for i, value in enumerate(trend):
        since = 0 if value != previous else since + 1
        previous = value
        out[i] = since
    return out


def _entry_ramp(bars: pd.DataFrame, features: pd.DataFrame, trend: np.ndarray) -> np.ndarray:
    """Full size once price is in the current trend's OTE zone or the timeout has
    passed; `OTE_ENTRY_SCALE` otherwise, so an un-retraced trend keeps some exposure.
    """
    close = bars["close"].to_numpy(dtype=float)
    in_ote_bull = (close >= features["ote_bull_bottom"].to_numpy()) & (
        close <= features["ote_bull_top"].to_numpy()
    )
    in_ote_bear = (close >= features["ote_bear_bottom"].to_numpy()) & (
        close <= features["ote_bear_top"].to_numpy()
    )
    in_ote = np.where(trend > 0, in_ote_bull, np.where(trend < 0, in_ote_bear, False))
    timed_out = _bars_since_flip(trend) >= OTE_ENTRY_TIMEOUT
    return np.where(in_ote | timed_out, 1.0, OTE_ENTRY_SCALE)


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    features = ict_features(bars)
    trend = features["trend"].replace(0, np.nan).ffill().fillna(0.0).to_numpy(dtype=float)
    vol = features["atr"] / bars["close"]
    scale = (TARGET_VOL / vol).clip(upper=1.0).fillna(0.0).to_numpy(dtype=float)
    ramp = _entry_ramp(bars, features, trend)
    target = np.clip(trend * scale * ramp, -1.0, 1.0)
    return pd.Series(_apply_rebalance_band(target, REBALANCE_BAND), index=bars.index, dtype=float)
