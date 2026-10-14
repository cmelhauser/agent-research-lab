"""Regime-first Bitcoin strategy: size, direction and timing are three separate layers.

Most of the prior single-layer strategies in this family let ICT market
structure decide direction *and* let ATR decide size, which conflates "is
this a trend worth following" with "how big should it be" -- the same local
2/5-bar swing break that flips the sign also happens to be the only thing
guarding against chop. This strategy keeps the three jobs separate, in the
order the goal names them:

1. **Size** -- causal, ATR-based volatility targeting (`TARGET_VOL`): an
   absolute risk budget, by design (a constant fraction-of-price swing per
   bar that one unit of exposure is allowed to carry), so it damps *any*
   time realized vol is high in absolute terms, including a sustained
   crash where "vol relative to itself" would have already adapted to the
   new normal and stopped damping. On top of it, a causal GARCH(1,1)
   regime gate (`_garch_regime_multiplier`, `lab.research.regime`) damps
   further when the variance forecast sits in the top `GARCH_QUANTILE` of
   its own trailing `REGIME_WINDOW` (about a year of 4h bars) -- a
   *relative* read of whether turbulence is unusual for recent conditions,
   which is the gate's whole point and a genuinely different signal from
   the absolute vol target next to it. An earlier round computed that
   quantile over the gate's *entire* history since inception instead of a
   bounded trailing window: BTC's 2020-2022 era is so much more volatile
   than anything since that, once it is inside an ever-growing lookback,
   it permanently sets the "high vol" bar, and no calmer later period can
   ever again clear it -- which is exactly why swapping the gate's formula
   (an ATR quantile, then GARCH) between rounds 1 and 2 produced
   *bit-identical* exposure: neither one was ever firing by the validation
   period. Bounding the lookback to the trailing year lets the gate
   respond to the regime it is actually in, while leaving the absolute vol
   target (a different job: a risk budget, not a regime read) untouched.

2. **Direction** -- a higher-timeframe bias, built by resampling the 4-hour
   bars into complete `HTF_RULE`-sized candles (`_build_htf_trend`) and
   reading *their* market-structure trend (BOS/MSS, the same mechanism as
   the 4-hour chart, just on bigger candles). This is long, short or flat
   until the next higher-timeframe candle completes, exactly the ICT
   top-down read: settle the higher-timeframe bias first, then only look
   for entries that agree with it. A candle's bias is locked in once it is
   complete (its last constituent 4-hour bar has closed) and only applies
   from the next candle on, so a bar never reacts to the very candle that
   is still forming it. A full calendar day (`HTF_SWING` confirmation bars
   either side of a daily pivot) flips only ~15 times a year on development
   data -- a clean top-down read, but on its own far too few direction
   changes to clear the strategy's trade-count floor once a no-trade band
   is added on top. `HTF_RULE = "8h"` (two 4-hour bars) keeps the same
   top-down mechanism while flipping often enough to do that without
   giving up the plateau found while tuning it (below).

3. **Entry timing** -- ICT's optimal trade entry (OTE): once the higher-
   timeframe bias picks a direction, the *local* 4-hour structure's OTE
   62-79% retracement zone of the active leg decides how much of that
   direction's size to take right now (`_entry_ramp`). A fresh bias chased
   immediately, before price pulls back into a decent zone, only gets a
   placeholder (`OTE_ENTRY_SCALE`) until it does, or until
   `OTE_ENTRY_TIMEOUT` bars pass and the entry-quality signal goes stale.
   ICT detectors never set the sign here -- they only pace how fast the
   bias-given direction is taken.

A no-trade band (`REBALANCE_BAND`) still only re-trades once the target
moves far enough from the held position to be a genuine shift, or whenever
the higher-timeframe bias flips (always acted on immediately).

`_position_pipeline` composes the three layers behind one flag per layer, so
`positions()` and `ablations()` (each named layer forced off, one at a time)
share the exact same code instead of two drifting copies.
"""

from collections.abc import Callable

import numpy as np
import pandas as pd

from lab.features.ict import IctParams, ict_features
from lab.research.regime import garch_variance

HTF_RULE = "8h"  # calendar rule the higher-timeframe bias is resampled to
HTF_BARS_PER_DAY = 2  # 8h / 4h; a candle short of this many bars is incomplete and dropped
HTF_SWING = 2  # bars of confirmation required on each side of a higher-timeframe swing pivot
HTF_PARAMS = IctParams(swing_left=HTF_SWING, swing_right=HTF_SWING)

STRUCTURE_SWING = 5  # bars of confirmation required on each side of a 4h swing pivot
STRUCTURE_PARAMS = IctParams(swing_left=STRUCTURE_SWING, swing_right=STRUCTURE_SWING)

TARGET_VOL = 0.0015  # ATR-as-fraction-of-price behind one unit of exposure
REGIME_WINDOW = 2190  # ~1 year of 4h bars: how much trailing history sets "high vol" for the gate
REBALANCE_BAND = 0.18  # minimum change in target exposure before re-trading
OTE_ENTRY_SCALE = 0.10  # size held on a new bias until it pulls back into its OTE zone
OTE_ENTRY_TIMEOUT = 10  # bars to wait for that pullback before taking full size anyway
GARCH_QUANTILE = 0.75  # damp size once the GARCH variance forecast is above this trailing share
GARCH_DAMP = 0.3  # size multiplier applied in that high-vol regime
GARCH_MIN_OBS = 500  # bars of returns before the first GARCH fit, and before any gate can fire
GARCH_REFIT_EVERY = 250  # bars between GARCH refits

Positions = Callable[[pd.DataFrame], pd.Series]


def _build_htf_trend(bars: pd.DataFrame) -> np.ndarray:
    """Higher-timeframe BOS/MSS trend, resampled from the 4h bars, read back one bar at a time.

    Only full `HTF_RULE` candles (`HTF_BARS_PER_DAY` constituent 4h bars) are
    built; a candle in progress -- including the one a bar itself belongs to
    -- never is. Each 4h bar is matched to the most recent higher-timeframe
    candle whose `available_at` (the last of its own constituents') falls
    strictly before that bar's own `event_time`, so a candle's bias only
    applies starting the next one, never to the bars that produced it.
    """
    period = bars["event_time"].dt.floor(HTF_RULE)
    grouped = bars.groupby(period)
    counts = grouped.size()
    htf = grouped.agg(
        open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last")
    )
    htf["available_at"] = grouped["available_at"].max()
    htf = htf[counts == HTF_BARS_PER_DAY].rename_axis("event_time").reset_index().sort_values("event_time")
    order = np.arange(len(bars))
    if htf.empty:
        return np.zeros(len(bars))
    trend = ict_features(htf, HTF_PARAMS)["trend"].to_numpy(dtype=float)
    merged = pd.merge_asof(
        pd.DataFrame({"event_time": bars["event_time"], "_order": order}),
        pd.DataFrame({"available_at": htf["available_at"], "trend": trend}),
        left_on="event_time",
        right_on="available_at",
        direction="backward",
        allow_exact_matches=False,
    ).sort_values("_order")
    return merged["trend"].fillna(0.0).to_numpy(dtype=float)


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


def _bars_since_flip(direction: np.ndarray) -> np.ndarray:
    """Bars elapsed since `direction` last changed value (0 on the bar it changes)."""
    out = np.zeros(len(direction))
    since = 0
    previous = 0.0
    for i, value in enumerate(direction):
        since = 0 if value != previous else since + 1
        previous = value
        out[i] = since
    return out


def _entry_ramp(bars: pd.DataFrame, features: pd.DataFrame, direction: np.ndarray) -> np.ndarray:
    """Full size once price is in the bias direction's OTE zone or the timeout has
    passed; `OTE_ENTRY_SCALE` otherwise, so a bias that never gets a pullback keeps
    some exposure. The zone itself is a purely local-structure concept (the leg that
    produced the most recent 4h break); only which side of it matters comes from
    the higher-timeframe direction.
    """
    close = bars["close"].to_numpy(dtype=float)
    in_ote_bull = (close >= features["ote_bull_bottom"].to_numpy()) & (
        close <= features["ote_bull_top"].to_numpy()
    )
    in_ote_bear = (close >= features["ote_bear_bottom"].to_numpy()) & (
        close <= features["ote_bear_top"].to_numpy()
    )
    in_ote = np.where(direction > 0, in_ote_bull, np.where(direction < 0, in_ote_bear, False))
    timed_out = _bars_since_flip(direction) >= OTE_ENTRY_TIMEOUT
    return np.where(in_ote | timed_out, 1.0, OTE_ENTRY_SCALE)


def _garch_regime_multiplier(bars: pd.DataFrame) -> np.ndarray:
    """1.0, except `GARCH_DAMP` where the GARCH(1,1) variance forecast is in the
    top `GARCH_QUANTILE` of its own trailing `REGIME_WINDOW` -- a forecast of the
    market's current turbulence relative to about the last year, not to the full
    history since inception (an expanding quantile can never again call a calmer
    era "high vol" once one violent era is inside its lookback).
    """
    returns = bars["close"].pct_change().fillna(0.0)
    variance = garch_variance(returns, min_obs=GARCH_MIN_OBS, refit_every=GARCH_REFIT_EVERY)
    threshold = variance.rolling(REGIME_WINDOW, min_periods=GARCH_MIN_OBS).quantile(GARCH_QUANTILE)
    flags = (variance >= threshold) & threshold.notna()
    return np.where(flags.fillna(False).to_numpy(), GARCH_DAMP, 1.0)


def _position_pipeline(
    bars: pd.DataFrame, *, use_regime: bool = True, use_htf: bool = True, use_ict: bool = True
) -> pd.Series:
    """The full strategy, with any one of its three layers switchable off."""
    features = ict_features(bars, STRUCTURE_PARAMS)
    vol = features["atr"] / bars["close"]
    direction = _build_htf_trend(bars) if use_htf else np.ones(len(bars))
    if use_regime:
        scale = (TARGET_VOL / vol).clip(upper=1.0).fillna(0.0).to_numpy(dtype=float)
        regime = _garch_regime_multiplier(bars)
    else:
        scale = np.ones(len(bars))
        regime = np.ones(len(bars))
    ramp = _entry_ramp(bars, features, direction) if use_ict else np.ones(len(bars))
    target = np.clip(direction * scale * ramp * regime, -1.0, 1.0)
    return pd.Series(_apply_rebalance_band(target, REBALANCE_BAND), index=bars.index, dtype=float)


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    return _position_pipeline(bars)


def ablations() -> dict[str, Positions]:
    """The strategy with one layer removed at a time.

    `no_regime` drops volatility targeting and the regime damp (full size
    whenever the bias is non-flat). `no_htf` drops the higher-timeframe bias
    and replaces it with a constant always-long direction, isolating what the
    daily read adds over no directional view at all. `no_ict` drops the OTE
    entry ramp (full size the instant the bias allows it, no pullback wait).
    Each should score a lower validation Sharpe than `positions()`, which is
    the evidence that the layer earns its place.
    """
    return {
        "no_regime": lambda bars: _position_pipeline(bars, use_regime=False),
        "no_htf": lambda bars: _position_pipeline(bars, use_htf=False),
        "no_ict": lambda bars: _position_pipeline(bars, use_ict=False),
    }
