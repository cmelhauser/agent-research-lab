"""swarm-complement: a fast breakout rule plus a capitulation-bounce rule, volatility sized.

Two sources of return that differ from the swarm's slow price-trend votes:

* Breakout: long after a close above the previous 60-bar high (10 days), flat after a close below the
  previous 20-bar low (3 days). It leaves within days, so it overlaps the slow trend agents (which hold for
  months) much less than a rule waiting for a slow average to turn. It enters only when recent volatility
  is above its own 120-day median: that keeps it apart from the volatility-compression ("squeeze")
  breakouts that sit in the swarm, which fire out of quiet markets.
* Capitulation bounce: long after a close deeper below the 30-day high than 2 normal-volatility 30-day moves
  (a washout in vol units, so it fires in quiet and loud markets alike), until the drop has healed to half
  that depth or 36 bars (6 days) have passed. This is the one place a long-only rule can earn while the
  60-day trend is down, which is where the trend agents lose.

The size is fixed when a position opens: target volatility divided by the volatility then, capped at 1.
"""

import numpy as np
import pandas as pd

BREAKOUT_IN = 60
BREAKOUT_OUT = 20
REGIME_VOL_WINDOW = 60
REGIME_WINDOW = 720
DROP_WINDOW = 180
DROP_ENTRY = 2.0
DROP_EXIT = 0.5
DROP_MAX_HOLD = 36
DROP_VOL_WINDOW = 360
SIZE_VOL_WINDOW = 60
TARGET_VOL = 0.8
BARS_PER_YEAR = 6 * 365


def _breakout(close: pd.Series) -> np.ndarray:
    """1.0 while in a breakout: enter above the prior high in a volatile market, leave below the low."""
    returns_vol = close.pct_change().rolling(REGIME_VOL_WINDOW).std()
    active = (returns_vol > returns_vol.rolling(REGIME_WINDOW).median()).to_numpy()
    high = close.rolling(BREAKOUT_IN).max().shift(1).to_numpy()
    low = close.rolling(BREAKOUT_OUT).min().shift(1).to_numpy()
    prices = close.to_numpy()
    out = np.zeros(len(prices))
    on = False
    for i, price in enumerate(prices):
        if np.isnan(high[i]) or np.isnan(low[i]):
            continue
        if on and price < low[i]:
            on = False
        elif not on and active[i] and price > high[i]:
            on = True
        out[i] = float(on)
    return out


def _bounce(close: pd.Series) -> np.ndarray:
    """1.0 while holding a bounce after a washout, measured in volatility units."""
    drop = np.log(close / close.rolling(DROP_WINDOW).max())
    sigma = close.pct_change().rolling(DROP_VOL_WINDOW).std() * np.sqrt(DROP_WINDOW)
    depth = (drop / sigma).to_numpy()
    out = np.zeros(len(depth))
    on = False
    held = 0
    for i, value in enumerate(depth):
        if np.isnan(value):
            continue
        if on:
            held += 1
            if value > -DROP_EXIT or held >= DROP_MAX_HOLD:
                on = False
        elif value < -DROP_ENTRY:
            on = True
            held = 0
        out[i] = float(on)
    return out


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position in [0, 1] per bar, decided at that bar's close."""
    close = bars["close"].astype(float)
    signal = np.maximum(_breakout(close), _bounce(close))
    vol = (close.pct_change().rolling(SIZE_VOL_WINDOW).std() * np.sqrt(BARS_PER_YEAR)).to_numpy()
    out = np.zeros(len(close))
    size = 0.0
    for i, flag in enumerate(signal):
        if flag == 0.0:
            size = 0.0
        elif i == 0 or signal[i - 1] == 0.0:
            size = min(1.0, TARGET_VOL / vol[i]) if vol[i] > 0 else 0.0
        out[i] = size
    return pd.Series(out, index=bars.index).clip(0.0, 1.0)
