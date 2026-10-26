"""ICT concepts as parameterized, causal detectors.

ICT ("Inner Circle Trader") concepts are usually applied by eye. Each is pinned
down here as an explicit rule with tunable parameters, so it can be tested and
backtested. Definitions are in docs/research/ict-definitions.md. All outputs
follow the causal contract in lab/features/__init__.py.

Bearish patterns are computed as bullish patterns on the mirrored chart
(prices negated, highs and lows swapped), so each concept has exactly one
implementation and the two directions can't drift apart.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import NamedTuple
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from lab.data.store import AVAILABLE_AT, EVENT_TIME
from lab.errors import DataError

PRICE_COLUMNS = ("open", "high", "low", "close")
NEW_YORK = ZoneInfo("America/New_York")
OTE_LEVELS = (0.62, 0.705, 0.79)  # retracement fractions of the leg: zone edge, sweet spot, zone edge


class Chart(NamedTuple):
    """OHLC arrays. `mirror()` turns bearish questions into bullish ones."""

    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray

    def mirror(self) -> Chart:
        """The chart upside down: negated prices, high and low swapped."""
        return Chart(-self.open, -self.low, -self.high, -self.close)


def validate_bars(bars: pd.DataFrame) -> None:
    """Bars need event/availability times, OHLC without gaps, and strictly increasing time."""
    missing = {EVENT_TIME, AVAILABLE_AT, *PRICE_COLUMNS} - set(bars.columns)
    if missing:
        raise DataError(f"bars are missing columns {sorted(missing)}")
    if bars[list(PRICE_COLUMNS)].isna().any().any():
        raise DataError("bars have missing prices")
    if not bars[EVENT_TIME].is_monotonic_increasing or not bars[EVENT_TIME].is_unique:
        raise DataError("bars must be sorted by event_time with no duplicates")
    if (
        (bars["high"] < bars[["open", "close", "low"]].max(axis=1))
        | (bars["low"] > bars[["open", "close"]].min(axis=1))
    ).any():
        raise DataError("bars have high/low inconsistent with open/close")


def _chart(bars: pd.DataFrame) -> Chart:
    """The bars' price columns as the arrays the detectors read."""
    return Chart(*(bars[c].to_numpy(dtype="float64") for c in PRICE_COLUMNS))


def _frame(bars: pd.DataFrame, columns: dict) -> pd.DataFrame:
    """A frame of detector columns on the bars' index."""
    return pd.DataFrame(columns, index=bars.index)


def _nan(n: int) -> np.ndarray:
    """An array of `n` NaNs."""
    return np.full(n, np.nan)


def atr(bars: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder's average true range; NaN until n bars exist."""
    c = _chart(bars)
    prev_close = np.concatenate(([np.nan], c.close[:-1]))
    true_range = np.nanmax(
        np.vstack([c.high - c.low, np.abs(c.high - prev_close), np.abs(c.low - prev_close)]), axis=0
    )
    out = _nan(len(bars))
    if len(bars) >= n:
        out[n - 1] = true_range[:n].mean()
        for i in range(n, len(bars)):
            out[i] = (out[i - 1] * (n - 1) + true_range[i]) / n
    return pd.Series(out, index=bars.index, name="atr")


def swings(bars: pd.DataFrame, left: int = 2, right: int = 2) -> pd.DataFrame:
    """Swing (fractal) highs and lows, reported on the bar that confirms them.

    A swing high at pivot p: high[p] is above every high in the `left` bars
    before it and at least every high in the `right` bars after it. It becomes
    known at the close of bar p + right, so that's the row it appears on.
    """
    c = _chart(bars)
    n = len(bars)
    swing_high, swing_low = _nan(n), _nan(n)
    high_pivot, low_pivot = np.full(n, -1), np.full(n, -1)
    for p in range(left, n - right):
        confirm = p + right
        if c.high[p] > c.high[p - left : p].max() and c.high[p] >= c.high[p + 1 : confirm + 1].max():
            swing_high[confirm], high_pivot[confirm] = c.high[p], p
        if c.low[p] < c.low[p - left : p].min() and c.low[p] <= c.low[p + 1 : confirm + 1].min():
            swing_low[confirm], low_pivot[confirm] = c.low[p], p
    return _frame(
        bars,
        {
            "swing_high": swing_high,
            "swing_high_pivot": high_pivot,
            "swing_low": swing_low,
            "swing_low_pivot": low_pivot,
        },
    )


def displacement(bars: pd.DataFrame, atr_mult: float = 1.5, atr_n: int = 14) -> pd.DataFrame:
    """Large-bodied candles: body >= atr_mult x the ATR as of the previous bar.

    Using the previous bar's ATR keeps a big candle from raising its own bar.
    """
    c = _chart(bars)
    prior_atr = atr(bars, atr_n).shift(1).to_numpy()
    body = c.close - c.open
    big = np.abs(body) >= atr_mult * prior_atr  # NaN ATR compares False
    return _frame(bars, {"disp_up": big & (body > 0), "disp_down": big & (body < 0)})


def _bullish_gaps(c: Chart, size_floor: np.ndarray) -> dict[str, np.ndarray]:
    """New bullish FVGs and the newest still unfilled, as of each bar."""
    n = len(c.high)
    new = np.zeros(n, bool)
    top, bottom, active_top, active_bottom = _nan(n), _nan(n), _nan(n), _nan(n)
    gaps: list[tuple[float, float]] = []  # (top, bottom), oldest first
    for i in range(n):
        gaps = [g for g in gaps if c.low[i] > g[1]]  # filled once a low reaches the bottom
        if i >= 2 and c.low[i] > c.high[i - 2] and c.low[i] - c.high[i - 2] >= size_floor[i]:
            new[i], top[i], bottom[i] = True, c.low[i], c.high[i - 2]
            gaps.append((c.low[i], c.high[i - 2]))
        if gaps:
            active_top[i], active_bottom[i] = gaps[-1]
    return {
        "new": new,
        "top": top,
        "bottom": bottom,
        "active_top": active_top,
        "active_bottom": active_bottom,
    }


def fair_value_gaps(bars: pd.DataFrame, min_gap_atr: float = 0.0, atr_n: int = 14) -> pd.DataFrame:
    """Three-candle imbalances and the most recent one still unfilled.

    Bullish FVG completed at bar i: low[i] > high[i-2]; the gap is
    (high[i-2], low[i]). Bearish: high[i] < low[i-2]; the gap is
    (high[i], low[i-2]). Gaps smaller than min_gap_atr x ATR are ignored. A
    bullish gap is filled once a later low reaches its bottom (bearish: a
    later high reaches its top). The active_* columns give the newest unfilled
    gap of each direction as of each bar's close.
    """
    c = _chart(bars)
    floor = (min_gap_atr * atr(bars, atr_n)).fillna(0.0 if min_gap_atr == 0 else np.inf).to_numpy()
    bull, bear = _bullish_gaps(c, floor), _bullish_gaps(c.mirror(), floor)
    return _frame(
        bars,
        {
            "fvg_bull_new": bull["new"],
            "fvg_bear_new": bear["new"],
            "fvg_bull_top": bull["top"],
            "fvg_bull_bottom": bull["bottom"],
            "fvg_bear_top": -bear["bottom"],
            "fvg_bear_bottom": -bear["top"],
            "fvg_active_bull_top": bull["active_top"],
            "fvg_active_bull_bottom": bull["active_bottom"],
            "fvg_active_bear_top": -bear["active_bottom"],
            "fvg_active_bear_bottom": -bear["active_top"],
        },
    )


def market_structure(bars: pd.DataFrame, swing: pd.DataFrame) -> pd.DataFrame:
    """Breaks of structure (BOS) and market structure shifts (MSS).

    A bullish BOS is a close above the last confirmed, unbroken swing high (as
    known before this bar); bearish mirrors it with swing lows. A BOS against
    the prevailing trend is also an MSS. Trend is +1 after a bullish break, -1
    after a bearish one, 0 before any.
    """
    close = _chart(bars).close
    swing_high, swing_low = swing["swing_high"].to_numpy(), swing["swing_low"].to_numpy()
    n = len(bars)
    out = {"trend": np.zeros(n, int), "break_level": _nan(n)}
    out |= {k: np.zeros(n, bool) for k in ("bos_up", "bos_down", "mss_up", "mss_down")}
    last_high = last_low = np.nan
    state = 0
    for i in range(n):
        if close[i] > last_high:  # False while NaN
            out["bos_up"][i], out["mss_up"][i], out["break_level"][i] = True, state == -1, last_high
            state, last_high = 1, np.nan
        elif close[i] < last_low:
            out["bos_down"][i], out["mss_down"][i], out["break_level"][i] = True, state == 1, last_low
            state, last_low = -1, np.nan
        out["trend"][i] = state
        if not np.isnan(swing_high[i]):
            last_high = swing_high[i]
        if not np.isnan(swing_low[i]):
            last_low = swing_low[i]
    return _frame(bars, out)


def _buy_side(c: Chart, swing_high: np.ndarray, tol: np.ndarray) -> dict[str, np.ndarray]:
    """Sweeps of resting buy-side liquidity, and the nearest level above the close."""
    n = len(c.high)
    sweep, equal = np.zeros(n, bool), np.zeros(n, int)
    level, nearest = _nan(n), _nan(n)
    resting: list[float] = []
    for i in range(n):
        taken = [lv for lv in resting if c.high[i] > lv]
        swept = [lv for lv in taken if c.close[i] < lv]
        if swept:
            sweep[i], level[i] = True, max(swept)
            equal[i] = sum(abs(lv - level[i]) <= tol[i] for lv in resting)
        resting = [lv for lv in resting if lv not in taken]
        if not np.isnan(swing_high[i]):
            resting.append(swing_high[i])
        above = [lv for lv in resting if lv > c.close[i]]
        nearest[i] = min(above) if above else np.nan
    return {"sweep": sweep, "equal": equal, "level": level, "nearest": nearest}


def liquidity(
    bars: pd.DataFrame, swing: pd.DataFrame, tolerance_atr: float = 0.1, atr_n: int = 14
) -> pd.DataFrame:
    """Resting liquidity at untaken swing points, and sweeps of it.

    Buy-side liquidity (BSL) rests above confirmed swing highs not yet traded
    through; sell-side (SSL) below swing lows. A sweep of BSL at bar i: the
    high trades above a resting level but the bar closes back below it. Any
    trade through a level removes it, whether swept or broken. `*_equal`
    counts the resting levels within tolerance_atr x ATR of the swept one
    (2+ means equal highs/lows, a stronger pool). nearest_bsl/ssl are the
    closest resting levels above/below the close.
    """
    c = _chart(bars)
    tol = (tolerance_atr * atr(bars, atr_n)).fillna(0.0).to_numpy()
    bsl = _buy_side(c, swing["swing_high"].to_numpy(), tol)
    ssl = _buy_side(c.mirror(), -swing["swing_low"].to_numpy(), tol)
    return _frame(
        bars,
        {
            "sweep_up": bsl["sweep"],
            "sweep_up_equal": bsl["equal"],
            "sweep_down": ssl["sweep"],
            "sweep_down_equal": ssl["equal"],
            "sweep_up_level": bsl["level"],
            "sweep_down_level": -ssl["level"],
            "nearest_bsl": bsl["nearest"],
            "nearest_ssl": -ssl["nearest"],
        },
    )


def _bullish_blocks(c: Chart, breaks: np.ndarray, moves: np.ndarray, lookback: int) -> tuple[np.ndarray, ...]:
    """Active bullish order-block zone (top, bottom) as of each bar."""
    n = len(c.close)
    top, bottom = _nan(n), _nan(n)
    down_close = c.close < c.open
    zone_top = zone_bottom = np.nan  # NaN: no active block
    for i in range(n):
        if c.close[i] < zone_bottom:  # False while NaN
            zone_top = zone_bottom = np.nan
        if breaks[i]:
            first_move = next((j for j in range(max(0, i - lookback), i + 1) if moves[j]), None)
            if first_move is not None:
                window = range(max(0, first_move - lookback), first_move)
                candle = next((j for j in reversed(window) if down_close[j]), None)
                if candle is not None:
                    zone_top, zone_bottom = c.high[candle], c.low[candle]
        top[i], bottom[i] = zone_top, zone_bottom
    return top, bottom


def order_blocks(
    bars: pd.DataFrame, structure: pd.DataFrame, disp: pd.DataFrame, lookback: int = 10
) -> pd.DataFrame:
    """The last opposite candle before a displacement that broke structure.

    On a bullish BOS at bar i with a bullish displacement candle in the move,
    the bullish order block is the last down-close candle in the `lookback`
    bars before that displacement; its zone is that candle's low..high. It
    stays active until a later close goes below its low. Bearish mirrors it.
    """
    c = _chart(bars)
    bull_top, bull_bottom = _bullish_blocks(
        c, structure["bos_up"].to_numpy(), disp["disp_up"].to_numpy(), lookback
    )
    bear_top, bear_bottom = _bullish_blocks(
        c.mirror(), structure["bos_down"].to_numpy(), disp["disp_down"].to_numpy(), lookback
    )
    return _frame(
        bars,
        {
            "ob_bull_top": bull_top,
            "ob_bull_bottom": bull_bottom,
            "ob_bear_top": -bear_bottom,
            "ob_bear_bottom": -bear_top,
        },
    )


def _bullish_ote(c: Chart, start: np.ndarray, cancel: np.ndarray, swing_low: np.ndarray) -> np.ndarray:
    """Bullish OTE (top, sweet, bottom) per bar, as a 3 x n array."""
    n = len(c.high)
    out = np.full((3, n), np.nan)
    last_low = np.nan
    leg: list[float] | None = None  # [leg_low, leg_high]
    for i in range(n):
        if start[i] and not np.isnan(last_low):
            leg = [last_low, c.high[i]]
        elif cancel[i]:
            leg = None
        if leg is not None:
            leg[1] = max(leg[1], c.high[i])
            if c.low[i] < leg[0]:
                leg = None
        if leg is not None:
            out[:, i] = [leg[1] - f * (leg[1] - leg[0]) for f in OTE_LEVELS]
        if not np.isnan(swing_low[i]):
            last_low = swing_low[i]
    return out


def ote(bars: pd.DataFrame, structure: pd.DataFrame, swing: pd.DataFrame) -> pd.DataFrame:
    """Optimal trade entry: the 62-79% retracement of the leg that broke structure.

    After a bullish break, the leg runs from the last confirmed swing low to
    the highest high since (updated bar by bar, so it only uses the past). The
    zone is leg_high - 0.79 x range up to leg_high - 0.62 x range, with the
    0.705 "sweet spot" in between. The setup ends on a bearish break or when
    price trades below the leg low. Bearish mirrors it.
    """
    c = _chart(bars)
    up, down = structure["bos_up"].to_numpy(), structure["bos_down"].to_numpy()
    bull = _bullish_ote(c, up, down, swing["swing_low"].to_numpy())
    bear = -_bullish_ote(c.mirror(), down, up, -swing["swing_high"].to_numpy())
    return _frame(
        bars,
        {
            "ote_bull_top": bull[0],
            "ote_bull_sweet": bull[1],
            "ote_bull_bottom": bull[2],
            "ote_bear_bottom": bear[0],
            "ote_bear_sweet": bear[1],
            "ote_bear_top": bear[2],
        },
    )


def premium_discount(bars: pd.DataFrame, swing: pd.DataFrame) -> pd.DataFrame:
    """Position of the close in the dealing range between the last swing high and low.

    0 is the range low, 1 the high; above 0.5 is premium, below is discount.
    """
    close = _chart(bars).close
    range_high = swing["swing_high"].ffill().to_numpy()
    range_low = swing["swing_low"].ffill().to_numpy()
    width = range_high - range_low
    with np.errstate(invalid="ignore", divide="ignore"):
        position = np.where(width > 0, (close - range_low) / width, np.nan)
    return _frame(
        bars,
        {
            "range_high": range_high,
            "range_low": range_low,
            "range_position": position,
            "in_premium": position > 0.5,
            "in_discount": position < 0.5,
        },
    )


KILLZONES = {  # minutes after midnight, New York local time, [start, end)
    "kz_asia": (20 * 60, 24 * 60),
    "kz_london": (2 * 60, 5 * 60),
    "kz_ny_am": (7 * 60, 10 * 60),
    "kz_ny_pm": (13 * 60 + 30, 16 * 60),
}


def killzones(bars: pd.DataFrame) -> pd.DataFrame:
    """Session windows by each bar's open time in New York (DST-aware)."""
    local = bars[EVENT_TIME].dt.tz_convert(NEW_YORK)
    minutes = (local.dt.hour * 60 + local.dt.minute).to_numpy()
    cols = {name: (minutes >= start) & (minutes < end) for name, (start, end) in KILLZONES.items()}
    return _frame(bars, {"ny_hour": local.dt.hour.to_numpy()} | cols)


def prior_day_levels(bars: pd.DataFrame) -> pd.DataFrame:
    """High and low of the previous New York calendar day (PDH/PDL).

    A day's levels apply only from the next day on, once that day is complete.
    Days are taken from bar open times in New York; a day with no bars leaves
    the following day without levels.
    """
    day = bars[EVENT_TIME].dt.tz_convert(NEW_YORK).dt.date
    daily = bars.groupby(day.to_numpy())[["high", "low"]].agg({"high": "max", "low": "min"})
    shifted = daily.set_axis([d + timedelta(days=1) for d in daily.index])
    return _frame(
        bars,
        {
            "pdh": day.map(shifted["high"]).to_numpy(dtype="float64"),
            "pdl": day.map(shifted["low"]).to_numpy(dtype="float64"),
        },
    )


@dataclass(frozen=True)
class IctParams:
    """Every tunable detector parameter in one place (a builder's search space)."""

    swing_left: int = 2
    swing_right: int = 2
    atr_n: int = 14
    displacement_atr: float = 1.5
    fvg_min_atr: float = 0.0
    equal_tolerance_atr: float = 0.1
    ob_lookback: int = 10


DEFAULT_PARAMS = IctParams()


def ict_features(bars: pd.DataFrame, params: IctParams = DEFAULT_PARAMS) -> pd.DataFrame:
    """All ICT detectors joined into one frame aligned with `bars`."""
    validate_bars(bars)
    swing = swings(bars, params.swing_left, params.swing_right)
    disp = displacement(bars, params.displacement_atr, params.atr_n)
    structure = market_structure(bars, swing)
    parts = [
        atr(bars, params.atr_n).to_frame(),
        swing,
        disp,
        structure,
        fair_value_gaps(bars, params.fvg_min_atr, params.atr_n),
        liquidity(bars, swing, params.equal_tolerance_atr, params.atr_n),
        order_blocks(bars, structure, disp, params.ob_lookback),
        ote(bars, structure, swing),
        premium_discount(bars, swing),
        killzones(bars),
        prior_day_levels(bars),
    ]
    return pd.concat([bars[[EVENT_TIME, AVAILABLE_AT]], *parts], axis=1)
