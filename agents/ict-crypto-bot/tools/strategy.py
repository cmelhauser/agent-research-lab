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

Market structure built on the smallest fractal swings (2 bars either
side of the pivot, the detector default) flags a fresh break on almost
every minor pullback, since a 2-bar pivot is barely a swing at all --
the trend sign then whips between +1 and -1 on noise instead of marking
real reversals, and a strategy that follows that sign pays the cost of
chasing every whipsaw. `STRUCTURE_PARAMS` instead builds the BOS/MSS
trend read (and everything downstream of it -- the OTE zone, order
blocks, premium/discount) on swings that need `STRUCTURE_SWING` bars of
confirmation on both sides, so only a pivot that actually held for a
while counts as structure. This is the same BOS/MSS mechanism, just
demanding more agreement from the chart before trusting a reversal --
genuine confluence instead of the first poke through a trivial fractal.

`TARGET_VOL` targets an absolute level of ATR-as-fraction-of-price, so
it only de-risks once volatility is high in absolute terms -- it stays
near full size through a calm regime even if that calm regime's own
volatility has just spiked relative to itself, which is exactly the kind
of early turbulence (sharp corrections, failed breakouts) that a
market-structure flip is too slow to catch, since a swing has to form
and get traded through before the trend read changes. A volatility
*regime* gate on top (the gate the goal names explicitly) compares each
bar's vol to its own trailing distribution (an expanding quantile, so it
adapts to whatever regime the market is in rather than one fixed
threshold calibrated to a different period) and damps size to
`VOL_REGIME_DAMP` whenever vol sits in the top `VOL_REGIME_QUANTILE` of
everything seen so far -- a relative, self-calibrating risk-off, not a
full flatten (which gave up too much of the trend on development data).

The BOS/MSS trend read is deliberately local -- it flips as soon as the
nearest `STRUCTURE_SWING`-bar swing is broken, which is what lets it
react quickly to a genuine reversal, but it has no sense of the bigger
picture: a correction inside a much larger trend can trip a local MSS
and flip the position against months of higher-timeframe direction. A
macro trend-regime gate compares price to its own long-run exponential
average (`MACRO_TREND_SPAN` bars, long enough to span many local
swings) and damps size to `MACRO_TREND_DAMP` whenever the local trend
read disagrees with that long-run direction -- the position-sizing
analogue of an ICT top-down read (take the higher-timeframe bias before
trusting a lower-timeframe break), applied here as one more size
multiplier rather than a new entry signal, so it never overrides local
structure, only discounts a local reversal that runs against the
long-run trend until structure and the macro bias agree again.
"""

import numpy as np
import pandas as pd

from lab.features.ict import IctParams, ict_features

STRUCTURE_SWING = 5  # bars of confirmation required on each side of a swing pivot
STRUCTURE_PARAMS = IctParams(swing_left=STRUCTURE_SWING, swing_right=STRUCTURE_SWING)
TARGET_VOL = 0.0015  # ATR-as-fraction-of-price behind one unit of exposure
REBALANCE_BAND = 0.2  # minimum change in target exposure before re-trading
OTE_ENTRY_SCALE = 0.2  # size held on a new trend until it pulls back into its OTE zone
OTE_ENTRY_TIMEOUT = 10  # bars to wait for that pullback before taking full size anyway
VOL_REGIME_QUANTILE = 0.7  # damp size once vol is above this share of its own trailing history
VOL_REGIME_DAMP = 0.3  # size multiplier applied in that high-vol regime
VOL_REGIME_MIN_PERIODS = 250  # bars of history before the regime gate turns on
MACRO_TREND_SPAN = 1000  # bars in the long-run EMA that sets the higher-timeframe bias
MACRO_TREND_DAMP = 0.2  # size multiplier when local structure disagrees with that bias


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


def _vol_regime_multiplier(vol: pd.Series) -> np.ndarray:
    """1.0, except `VOL_REGIME_DAMP` where vol is in the top `VOL_REGIME_QUANTILE`
    of its own expanding history -- a relative, self-calibrating risk-off that
    reacts to a volatility spike immediately, rather than waiting for a swing to
    confirm a trend change.
    """
    threshold = vol.expanding(min_periods=VOL_REGIME_MIN_PERIODS).quantile(VOL_REGIME_QUANTILE)
    high_vol = (vol >= threshold) & threshold.notna()
    return np.where(high_vol.to_numpy(), VOL_REGIME_DAMP, 1.0)


def _macro_trend_multiplier(bars: pd.DataFrame, trend: np.ndarray) -> np.ndarray:
    """1.0, except `MACRO_TREND_DAMP` where the local BOS/MSS trend disagrees with
    price's side of its own long-run EMA -- a higher-timeframe bias check that
    discounts (never overrides) a local reversal running against the macro trend.
    """
    macro_ema = bars["close"].ewm(span=MACRO_TREND_SPAN, min_periods=MACRO_TREND_SPAN).mean()
    diff = (bars["close"] - macro_ema).to_numpy()
    macro_bias = np.sign(diff)
    known = ~np.isnan(diff)
    disagree = known & (macro_bias != 0) & (trend != 0) & (macro_bias != np.sign(trend))
    return np.where(disagree, MACRO_TREND_DAMP, 1.0)


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    features = ict_features(bars, STRUCTURE_PARAMS)
    trend = features["trend"].replace(0, np.nan).ffill().fillna(0.0).to_numpy(dtype=float)
    vol = features["atr"] / bars["close"]
    scale = (TARGET_VOL / vol).clip(upper=1.0).fillna(0.0).to_numpy(dtype=float)
    ramp = _entry_ramp(bars, features, trend)
    regime = _vol_regime_multiplier(vol)
    macro = _macro_trend_multiplier(bars, trend)
    target = np.clip(trend * scale * ramp * regime * macro, -1.0, 1.0)
    return pd.Series(_apply_rebalance_band(target, REBALANCE_BAND), index=bars.index, dtype=float)
