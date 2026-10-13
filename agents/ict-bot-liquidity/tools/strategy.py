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
run to). The sequence is what decides and sizes every real trade -- full
`POSITION_SCALE` is only taken from a timed entry to its own stop or target --
and the moment a trade closes (by its own stop or target) the position goes
flat again and waits idle for an entirely fresh setup, rather than coasting
on the prior bias.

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

A sixth layer, a reduced-size `BASELINE_SCALE` of the established bias held
between an entry's exit and the next confirmed entry (`persist_bias`, added
round 3), was removed round 4: it scored a higher development Sharpe than
without it (1.324 vs 1.282, a thin margin), but on the two real evals that
actually measured it, adding it made both `dsr` (0.0186 -> 0.0146) and
`max_drawdown` (0.137 -> 0.150) worse, not better -- the thin dev edge did
not transfer, and development `fold_win_share` did not move either way
(0.75 with or without it). Per the goal's own instruction, a layer that
does not help on the metric that matters is removed rather than kept, so
`ablations()` has four entries again, not five.

Round 1's fifth layer, stop-distance-based position sizing, was dropped this
round rather than kept as a passenger: measured against development data it
always scored a *higher* Sharpe once removed (wide-stop setups, from bigger
market-structure legs, are not lower quality, so shrinking their size only
added sizing noise), which is exactly the goal's own instruction -- a layer
that doesn't help should be removed, not just flagged. Every entry now takes
the same fixed `POSITION_SCALE` of full size; since a uniform scale leaves
the position return stream's Sharpe unchanged (only `max_drawdown` scales
with it), `POSITION_SCALE` is picked purely for a `max_drawdown` margin
under the 0.2 cap, not for any fit to the Sharpe/trades/fold numbers.

`STRUCTURE_SWING` builds the swing points behind BOS/MSS/liquidity/OTE on a
4-bar fractal instead of the detector's 2-bar default: a 2-bar pivot is
barely a swing, so sweeps and shifts built on it fire on every minor pullback
instead of real reversals. Round 4 re-checked this choice directly (it had
only ever been compared against the 2-bar default, not swept) and found it
is *not* the broad plateau ict-crypto-bot's continuous trend read gets from
the same parameter: re-optimizing `MSS_TIMEOUT`/`ENTRY_TIMEOUT` at each of
3, 5, 6, 7, 8 still leaves every one of them at roughly half this sequence's
development Sharpe and fold-win-share. That is a real fragility this
discrete entry-trigger architecture has and the continuous one doesn't --
flagged here rather than acted on, since neither a hard-vote nor a
soft-averaged ensemble across nearby swing lengths, tried as a fix, beat or
robustly matched the single 4-bar pick without introducing a new knife-edge
of its own; a future round should treat this as the priority de-risking
target rather than add further sizing/filtering layers on top of it.
`MSS_TIMEOUT` and
`ENTRY_TIMEOUT` were widened from round 1's values: with a 4-bar swing, a
shift needs several confirmed swings to develop, so a short MSS window
expired genuine reversals before they could register (development Sharpe was
negative or a knife-edge function of `MSS_TIMEOUT` below ~50 bars, and
stable and positive from ~50 to ~120). The entry check now tests whether the
bar's *range* (not just its close) touched the FVG/OTE zone -- "price
retraced into the zone" is a trade claim, not a close-of-bar claim, and on
coarse 4h bars requiring the close itself to land inside a narrow zone missed
most genuine touches.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from lab.features.ict import IctParams, ict_features

STRUCTURE_SWING = 4  # bars of confirmation required on each side of a swing pivot
STRUCTURE_PARAMS = IctParams(swing_left=STRUCTURE_SWING, swing_right=STRUCTURE_SWING)

MSS_TIMEOUT = 120  # bars to wait for a confirming market structure shift after a sweep
ENTRY_TIMEOUT = 15  # bars to wait for an FVG/OTE retracement after a shift confirms
STOP_BUFFER_ATR = 0.25  # cushion beyond the swept/broken level, in ATR, against noise
POSITION_SCALE = 0.6  # fixed fraction of full size every entry takes (a leverage/
# drawdown-margin dial, not a sizing signal: scaling every entry by the same
# constant leaves the return stream's Sharpe unchanged, see module docstring)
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


FULL_CONFIG = SequenceConfig()


def _range_overlaps(low: float, high: float, zone: tuple[float, float]) -> bool:
    """Whether bar [`low`, `high`] overlaps a (top, bottom) zone."""
    top, bottom = zone
    return low <= top and high >= bottom if np.isfinite(top) and np.isfinite(bottom) else False


def _in_entry_zone(
    low: float,
    high: float,
    zone_a: tuple[float, float],
    zone_b: tuple[float, float],
) -> bool:
    """Whether bar [`low`, `high`] overlaps either of two (top, bottom) zones."""
    return _range_overlaps(low, high, zone_a) or _range_overlaps(low, high, zone_b)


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
    """Whether bar `i`'s range touches the FVG/OTE entry zone for `bias`'s direction."""
    if not cfg.require_entry_timing:
        return True
    if bias > 0:
        return _in_entry_zone(
            arrays.low[i],
            arrays.high[i],
            (arrays.ote_bull_top[i], arrays.ote_bull_bottom[i]),
            (arrays.fvg_bull_top[i], arrays.fvg_bull_bottom[i]),
        )
    return _in_entry_zone(
        arrays.low[i],
        arrays.high[i],
        (arrays.ote_bear_top[i], arrays.ote_bear_bottom[i]),
        (arrays.fvg_bear_top[i], arrays.fvg_bear_bottom[i]),
    )


def _enter_position(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
    """Size and open the position that a confirmed, timed entry triggers."""
    entry_price = arrays.close[i]
    buffer = STOP_BUFFER_ATR * (arrays.atr[i] if np.isfinite(arrays.atr[i]) else 0.0)
    st.stop_level = st.stop_ref - buffer if st.bias > 0 else st.stop_ref + buffer
    stop_distance = abs(entry_price - st.stop_level)
    st.size = POSITION_SCALE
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


def _step_wait_mss(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
    """Advance a sweep waiting for its confirming market structure shift."""
    st.timer += 1
    confirmed = arrays.mss_up[i] if st.bias > 0 else arrays.mss_down[i]
    if confirmed:
        st.phase, st.timer = _WAIT_ENTRY, 0
    elif st.timer > MSS_TIMEOUT:
        st.phase = _IDLE
    return 0.0


def _step_idle(arrays: _SeqArrays, cfg: SequenceConfig, i: int, st: _SeqState) -> float:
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
    return 0.0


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
            out[i] = _step_wait_mss(arrays, cfg, i, st)
        else:
            out[i] = _step_idle(arrays, cfg, i, st)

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
    }
