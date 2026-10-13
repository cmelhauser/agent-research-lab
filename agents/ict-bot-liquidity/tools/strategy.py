"""A composed ICT trade sequence: sweep, then shift, then a timed entry.

The goal names one specific chain of ICT concepts, in order, rather than a
continuous indicator blend: a liquidity sweep (a resting swing level is
traded through and the bar closes back inside it -- a stop hunt), then a
market structure shift (MSS: a break of structure against the prior trend)
confirming that the sweep was a genuine reversal and not just noise, then an
entry once price retraces into a fair value gap or the 62-79% optimal trade
entry (OTE) zone of the leg that produced the shift -- never chasing the
break itself. The stop sits beyond the level that was swept (the liquidity
that was hunted shouldn't be revisited); the target is the nearest resting
liquidity pool on the other side (the next place smart money is expected to
run to). The position is held flat between sequences and only live from
entry to exit, so `trades` counts real entries and exits rather than
continuous resizing.

This is a state machine over bars, not a per-bar indicator formula, because
"wait for X, then Y, then Z, holding between entry and exit" is inherently
sequential. Each step only reads the current and past rows of the (already
causal) ICT feature frame, so the whole sequence stays causal: cutting the
data short can only erase a setup that hadn't finished yet, never change one
that already had.

Every stage below is optional through `SequenceConfig`, and `ablations()`
removes exactly one stage at a time (the same state machine, not a separate
implementation) so each layer's contribution can be measured directly against
the full sequence rather than assumed:

- `require_sweep`: without it, a market structure shift alone starts a setup
  (skipping the "was liquidity actually hunted first" filter), and the stop
  falls back to the broken structure level itself.
- `require_mss`: without it, a sweep alone starts a setup in the sweep's
  implied reversal direction, skipping confirmation that structure actually
  shifted.
- `require_entry_timing`: without it, a confirmed setup enters immediately
  rather than waiting for a retracement into an FVG or OTE zone.
- `use_target`: without it, a position is only closed by its stop (or never,
  within the data), never by reaching the opposing liquidity pool.
- `risk_sizing`: without it, every entry takes full size instead of sizing
  down when the stop sits further away.

`STRUCTURE_SWING` builds the swing points behind BOS/MSS/liquidity/OTE on a
5-bar fractal instead of the detector's 2-bar default, the same de-noising
`lab.features.ict.IctParams` tune ict-crypto-bot's round 5 found generalizes
(a property of the detector's swing mechanics, not a fit to one price path):
a 2-bar pivot is barely a swing, so sweeps and shifts built on it fire on
every minor pullback instead of real reversals.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from lab.features.ict import IctParams, ict_features

STRUCTURE_SWING = 5  # bars of confirmation required on each side of a swing pivot
STRUCTURE_PARAMS = IctParams(swing_left=STRUCTURE_SWING, swing_right=STRUCTURE_SWING)

MSS_TIMEOUT = 30  # bars to wait for a confirming market structure shift after a sweep
ENTRY_TIMEOUT = 20  # bars to wait for an FVG/OTE retracement after a shift confirms
STOP_BUFFER_ATR = 0.25  # cushion beyond the swept/broken level, in ATR, against noise
RISK_PER_TRADE = 0.02  # price-distance fraction to the stop that earns full size
TARGET_FALLBACK_R = 2.0  # multiple of the stop distance used as a target if no
# opposing liquidity pool is resting at entry time

_IDLE, _WAIT_MSS, _WAIT_ENTRY, _IN_POSITION = range(4)


@dataclass(frozen=True)
class SequenceConfig:
    """Which stages of the composed trade sequence are active."""

    require_sweep: bool = True
    require_mss: bool = True
    require_entry_timing: bool = True
    use_target: bool = True
    risk_sizing: bool = True


FULL_CONFIG = SequenceConfig()


def _in_entry_zone(
    close: float,
    top_a: float,
    bottom_a: float,
    top_b: float,
    bottom_b: float,
) -> bool:
    """Whether `close` sits inside either of two (top, bottom) retracement zones."""
    in_a = bottom_a <= close <= top_a if np.isfinite(top_a) and np.isfinite(bottom_a) else False
    in_b = bottom_b <= close <= top_b if np.isfinite(top_b) and np.isfinite(bottom_b) else False
    return in_a or in_b


@dataclass
class _SeqArrays:  # pylint: disable=too-many-instance-attributes
    """The per-bar numpy views `_run_sequence`'s state handlers read from."""

    close: np.ndarray
    high: np.ndarray
    low: np.ndarray
    atr: np.ndarray
    sweep_up: np.ndarray
    sweep_down: np.ndarray
    sweep_up_level: np.ndarray
    sweep_down_level: np.ndarray
    mss_up: np.ndarray
    mss_down: np.ndarray
    break_level: np.ndarray
    nearest_bsl: np.ndarray
    nearest_ssl: np.ndarray
    ote_bull_top: np.ndarray
    ote_bull_bottom: np.ndarray
    ote_bear_top: np.ndarray
    ote_bear_bottom: np.ndarray
    fvg_bull_top: np.ndarray
    fvg_bull_bottom: np.ndarray
    fvg_bear_top: np.ndarray
    fvg_bear_bottom: np.ndarray


@dataclass
class _SeqState:
    """The state machine's mutable position, carried across bars."""

    phase: int = _IDLE
    bias: float = 0.0
    timer: int = 0
    stop_ref: float = np.nan
    stop_level: float = np.nan
    target_level: float = np.nan
    size: float = 0.0


def _unpack_arrays(bars: pd.DataFrame, features: pd.DataFrame) -> _SeqArrays:
    """Pull every array `_run_sequence`'s handlers need out of `bars`/`features`."""
    return _SeqArrays(
        close=bars["close"].to_numpy(dtype=float),
        high=bars["high"].to_numpy(dtype=float),
        low=bars["low"].to_numpy(dtype=float),
        atr=features["atr"].to_numpy(dtype=float),
        sweep_up=features["sweep_up"].to_numpy(dtype=bool),
        sweep_down=features["sweep_down"].to_numpy(dtype=bool),
        sweep_up_level=features["sweep_up_level"].to_numpy(dtype=float),
        sweep_down_level=features["sweep_down_level"].to_numpy(dtype=float),
        mss_up=features["mss_up"].to_numpy(dtype=bool),
        mss_down=features["mss_down"].to_numpy(dtype=bool),
        break_level=features["break_level"].to_numpy(dtype=float),
        nearest_bsl=features["nearest_bsl"].to_numpy(dtype=float),
        nearest_ssl=features["nearest_ssl"].to_numpy(dtype=float),
        ote_bull_top=features["ote_bull_top"].to_numpy(dtype=float),
        ote_bull_bottom=features["ote_bull_bottom"].to_numpy(dtype=float),
        ote_bear_top=features["ote_bear_top"].to_numpy(dtype=float),
        ote_bear_bottom=features["ote_bear_bottom"].to_numpy(dtype=float),
        fvg_bull_top=features["fvg_active_bull_top"].to_numpy(dtype=float),
        fvg_bull_bottom=features["fvg_active_bull_bottom"].to_numpy(dtype=float),
        fvg_bear_top=features["fvg_active_bear_top"].to_numpy(dtype=float),
        fvg_bear_bottom=features["fvg_active_bear_bottom"].to_numpy(dtype=float),
    )


def _step_in_position(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
    """Advance a held position: exit on stop or target, else stay sized as-is."""
    stopped = arrays.low[i] <= st.stop_level if st.bias > 0 else arrays.high[i] >= st.stop_level
    reached = cfg.use_target and (
        arrays.high[i] >= st.target_level if st.bias > 0 else arrays.low[i] <= st.target_level
    )
    if stopped or reached:
        st.phase, st.size = _IDLE, 0.0
    return st.bias * st.size


def _entry_in_zone(arrays: _SeqArrays, cfg: SequenceConfig, i: int, bias: float) -> bool:
    """Whether bar `i` retraces into the FVG/OTE entry zone for `bias`'s direction."""
    if not cfg.require_entry_timing:
        return True
    if bias > 0:
        return _in_entry_zone(
            arrays.close[i],
            arrays.ote_bull_top[i],
            arrays.ote_bull_bottom[i],
            arrays.fvg_bull_top[i],
            arrays.fvg_bull_bottom[i],
        )
    return _in_entry_zone(
        arrays.close[i],
        arrays.ote_bear_top[i],
        arrays.ote_bear_bottom[i],
        arrays.fvg_bear_top[i],
        arrays.fvg_bear_bottom[i],
    )


def _enter_position(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
    """Size and open the position that a confirmed, timed entry triggers."""
    entry_price = arrays.close[i]
    buffer = STOP_BUFFER_ATR * (arrays.atr[i] if np.isfinite(arrays.atr[i]) else 0.0)
    st.stop_level = st.stop_ref - buffer if st.bias > 0 else st.stop_ref + buffer
    stop_distance = abs(entry_price - st.stop_level)
    frac = stop_distance / entry_price if entry_price > 0 else np.nan
    if cfg.risk_sizing and np.isfinite(frac) and frac > 1e-9:
        st.size = float(np.clip(RISK_PER_TRADE / frac, 0.0, 1.0))
    else:
        st.size = 1.0
    opposing = arrays.nearest_bsl[i] if st.bias > 0 else arrays.nearest_ssl[i]
    if cfg.use_target and np.isfinite(opposing):
        st.target_level = opposing
    elif cfg.use_target:
        st.target_level = entry_price + st.bias * TARGET_FALLBACK_R * stop_distance
    st.phase = _IN_POSITION
    return st.bias * st.size


def _step_wait_entry(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
    """Advance a confirmed setup waiting for its timed retracement entry."""
    st.timer += 1
    if _entry_in_zone(arrays, cfg, i, st.bias):
        return _enter_position(arrays, cfg, i, st)
    if st.timer > ENTRY_TIMEOUT:
        st.phase = _IDLE
    return 0.0


def _step_wait_mss(arrays: _SeqArrays, i: int, st: _SeqState) -> None:
    """Advance a sweep waiting for its confirming market structure shift."""
    st.timer += 1
    confirmed = arrays.mss_up[i] if st.bias > 0 else arrays.mss_down[i]
    if confirmed:
        st.phase, st.timer = _WAIT_ENTRY, 0
    elif st.timer > MSS_TIMEOUT:
        st.phase = _IDLE


def _step_idle(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> None:
    """Look for the next trigger: a sweep, or (without `require_sweep`) an MSS alone."""
    if cfg.require_sweep and cfg.require_mss:
        if arrays.sweep_down[i]:
            st.bias, st.stop_ref, st.phase, st.timer = 1.0, arrays.sweep_down_level[i], _WAIT_MSS, 0
        elif arrays.sweep_up[i]:
            st.bias, st.stop_ref, st.phase, st.timer = -1.0, arrays.sweep_up_level[i], _WAIT_MSS, 0
    elif cfg.require_sweep:
        if arrays.sweep_down[i]:
            st.bias, st.stop_ref, st.phase, st.timer = 1.0, arrays.sweep_down_level[i], _WAIT_ENTRY, 0
        elif arrays.sweep_up[i]:
            st.bias, st.stop_ref, st.phase, st.timer = -1.0, arrays.sweep_up_level[i], _WAIT_ENTRY, 0
    elif arrays.mss_up[i] and np.isfinite(arrays.break_level[i]):
        st.bias, st.stop_ref, st.phase, st.timer = 1.0, arrays.break_level[i], _WAIT_ENTRY, 0
    elif arrays.mss_down[i] and np.isfinite(arrays.break_level[i]):
        st.bias, st.stop_ref, st.phase, st.timer = -1.0, arrays.break_level[i], _WAIT_ENTRY, 0


def _run_sequence(bars: pd.DataFrame, features: pd.DataFrame, cfg: SequenceConfig) -> np.ndarray:
    """Replay the sweep -> shift -> timed-entry -> held-exit state machine."""
    arrays = _unpack_arrays(bars, features)
    out = np.zeros(len(bars))
    st = _SeqState()

    for i in range(len(bars)):
        if st.phase == _IN_POSITION:
            out[i] = _step_in_position(arrays, cfg, i, st)
        elif st.phase == _WAIT_ENTRY:
            out[i] = _step_wait_entry(arrays, cfg, i, st)
        elif st.phase == _WAIT_MSS:
            _step_wait_mss(arrays, i, st)
        else:
            _step_idle(arrays, cfg, i, st)

    return out


def _strategy_with_config(cfg: SequenceConfig) -> Callable[[pd.DataFrame], pd.Series]:
    """Build a `positions(bars)` function that runs the sequence under `cfg`."""

    def _positions(bars: pd.DataFrame) -> pd.Series:
        features = ict_features(bars, STRUCTURE_PARAMS)
        return pd.Series(_run_sequence(bars, features, cfg), index=bars.index, dtype=float)

    return _positions


def positions(bars: pd.DataFrame) -> pd.Series:
    """Target position per bar in [-1, 1], decided at each bar's close."""
    return _strategy_with_config(FULL_CONFIG)(bars)


def ablations() -> dict[str, Callable[[pd.DataFrame], pd.Series]]:
    """The full sequence with exactly one stage removed, one entry per stage."""
    return {
        "no_sweep": _strategy_with_config(replace(FULL_CONFIG, require_sweep=False)),
        "no_mss": _strategy_with_config(replace(FULL_CONFIG, require_mss=False)),
        "no_entry_timing": _strategy_with_config(replace(FULL_CONFIG, require_entry_timing=False)),
        "no_target": _strategy_with_config(replace(FULL_CONFIG, use_target=False)),
        "no_risk_sizing": _strategy_with_config(replace(FULL_CONFIG, risk_sizing=False)),
    }
