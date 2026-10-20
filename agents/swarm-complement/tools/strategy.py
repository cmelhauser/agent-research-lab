"""swarm-complement: a fast breakout rule plus a capitulation-bounce rule, volatility sized.

Two sources of return that differ from the swarm's slow price-trend votes:

* Breakout: long after a close above the previous 60-bar high (10 days), flat after a close below the
  previous 20-bar low (3 days). It leaves within days, so it overlaps the slow trend agents (which hold for
  months) much less than a rule waiting for a slow average to turn. It also leaves when the close falls 3
  volatility units below the highest close since entry. A breakout that starts in a volatile market (recent
  volatility above its own 120-day median) takes full weight; one that starts in a quiet market takes a
  quarter of it, because quiet-market breakouts are the volatility-compression ("squeeze") breakouts that
  sit in the swarm. Dropping them altogether cost return and delta Sharpe; down-weighting them keeps the
  return and cuts the correlation.
* Capitulation bounce: long after a close deeper below the 30-day high than 2 normal-volatility 30-day moves
  (a washout in vol units, so it fires in quiet and loud markets alike), until the drop has healed to half
  that depth or 36 bars (6 days) have passed. This is the one place a long-only rule can earn while the
  60-day trend is down, which is where the trend agents lose.

A breakout position follows the market's volatility while it is open: target volatility divided by the
trailing 60-bar volatility, capped at 1 (a volatility-managed position keeps its risk steady instead of
drifting). The bounce is not scaled this way: its entry is already measured in volatility units, and
volatility is highest right after a washout, so a volatility scale would shrink it exactly where its edge is
largest.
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
BARS_PER_DAY = 6
BARS_PER_YEAR = BARS_PER_DAY * 365
CALM_WEIGHT = 0.8
CHANDELIER = 3.0


def _breakout(close: pd.Series) -> np.ndarray:
    """Weight of the breakout rule per bar: 0 when flat, CALM_WEIGHT or 1.0 while in a breakout.

    Enter above the prior high, leave below the prior low or when the close falls more than
    CHANDELIER volatility units below the highest close since entry. The weight is set by the market's
    volatility at entry (full in a volatile market, reduced in a calm one).
    """
    returns_vol = close.pct_change().rolling(REGIME_VOL_WINDOW).std()
    active = (returns_vol > returns_vol.rolling(REGIME_WINDOW).median()).to_numpy()
    high = close.rolling(BREAKOUT_IN).max().shift(1).to_numpy()
    low = close.rolling(BREAKOUT_OUT).min().shift(1).to_numpy()
    sigma = returns_vol.to_numpy()
    prices = close.to_numpy()
    out = np.zeros(len(prices))
    on = False
    weight = 0.0
    peak = 0.0
    for i, price in enumerate(prices):
        if np.isnan(high[i]) or np.isnan(low[i]) or np.isnan(sigma[i]):
            continue
        if on:
            peak = max(peak, price)
            if price < low[i] or price < peak * (1.0 - CHANDELIER * sigma[i] * np.sqrt(BARS_PER_DAY)):
                on = False
        elif price > high[i]:
            on = True
            peak = price
            weight = 1.0 if active[i] else CALM_WEIGHT
        out[i] = weight if on else 0.0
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
    breakout = _breakout(close)
    vol = (close.pct_change().rolling(SIZE_VOL_WINDOW).std() * np.sqrt(BARS_PER_YEAR)).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        size = np.where(vol > 0, np.minimum(1.0, TARGET_VOL / vol), 0.0)
    held = np.maximum(breakout * size, _bounce(close))
    return pd.Series(np.nan_to_num(held), index=bars.index).clip(0.0, 1.0)
