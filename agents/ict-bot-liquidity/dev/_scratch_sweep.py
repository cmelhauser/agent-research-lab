"""Sweep `MSS_TIMEOUT`/`ENTRY_TIMEOUT` and count how often each stage resolves.

This mirrors the sweep -> shift -> timed-entry state transitions in
`tools/strategy.py` (with its own self-contained loop, so it stays free to
try timeout values the real strategy doesn't use) to see how sensitive the
"mss_confirmed" / "entries" / "entry_timeouts" counts are to the two timeout
parameters, before deciding whether either is worth tuning away from its
current default. Run from the repo root:

    .venv/bin/python agents/ict-bot-liquidity/dev/_scratch_sweep.py
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from lab.features.ict import IctParams, ict_features  # noqa: E402
from lab.research.dev import dev_bars  # noqa: E402

_IDLE, _WAIT_MSS, _WAIT_ENTRY = range(3)
SWING = 2
MSS_TIMEOUTS = [60, 120]
ENTRY_TIMEOUTS = [20, 40, 80, 160]


def _in_entry_zone(close: float, top_a: float, bottom_a: float, top_b: float, bottom_b: float) -> bool:
    """Whether `close` sits inside either of two (top, bottom) retracement zones."""
    in_a = bottom_a <= close <= top_a if np.isfinite(top_a) and np.isfinite(bottom_a) else False
    in_b = bottom_b <= close <= top_b if np.isfinite(top_b) and np.isfinite(bottom_b) else False
    return in_a or in_b


def _count_outcomes(
    bars: pd.DataFrame, features: pd.DataFrame, mss_timeout: int, entry_timeout: int
) -> dict[str, int]:
    """Replay the sweep -> MSS -> timed-entry chain once, counting how it resolves."""
    close = bars["close"].to_numpy(float)
    sweep_up = features["sweep_up"].to_numpy(bool)
    sweep_down = features["sweep_down"].to_numpy(bool)
    mss_up = features["mss_up"].to_numpy(bool)
    mss_down = features["mss_down"].to_numpy(bool)
    ote_bull_top = features["ote_bull_top"].to_numpy(float)
    ote_bull_bottom = features["ote_bull_bottom"].to_numpy(float)
    ote_bear_top = features["ote_bear_top"].to_numpy(float)
    ote_bear_bottom = features["ote_bear_bottom"].to_numpy(float)
    fvg_bull_top = features["fvg_active_bull_top"].to_numpy(float)
    fvg_bull_bottom = features["fvg_active_bull_bottom"].to_numpy(float)
    fvg_bear_top = features["fvg_active_bear_top"].to_numpy(float)
    fvg_bear_bottom = features["fvg_active_bear_bottom"].to_numpy(float)

    state, timer, bias = _IDLE, 0, 0
    counts = {"mss_confirmed": 0, "entries": 0, "entry_timeouts": 0}
    for i in range(len(close)):
        if state == _IDLE:
            if sweep_down[i]:
                bias, state, timer = 1, _WAIT_MSS, 0
            elif sweep_up[i]:
                bias, state, timer = -1, _WAIT_MSS, 0
        elif state == _WAIT_MSS:
            timer += 1
            confirmed = mss_up[i] if bias > 0 else mss_down[i]
            if confirmed:
                state, timer = _WAIT_ENTRY, 0
                counts["mss_confirmed"] += 1
            elif timer > mss_timeout:
                state = _IDLE
        else:  # _WAIT_ENTRY
            timer += 1
            if bias > 0:
                in_zone = _in_entry_zone(
                    close[i], ote_bull_top[i], ote_bull_bottom[i], fvg_bull_top[i], fvg_bull_bottom[i]
                )
            else:
                in_zone = _in_entry_zone(
                    close[i], ote_bear_top[i], ote_bear_bottom[i], fvg_bear_top[i], fvg_bear_bottom[i]
                )
            if in_zone:
                state = _IDLE
                counts["entries"] += 1
            elif timer > entry_timeout:
                state = _IDLE
                counts["entry_timeouts"] += 1
    return counts


def main() -> None:
    """Print mss/entry-timeout outcome counts over every (mss_timeout, entry_timeout) pair."""
    bars = dev_bars()
    features = ict_features(bars, IctParams(swing_left=SWING, swing_right=SWING))
    for mss_timeout in MSS_TIMEOUTS:
        for entry_timeout in ENTRY_TIMEOUTS:
            counts = _count_outcomes(bars, features, mss_timeout, entry_timeout)
            print(mss_timeout, entry_timeout, counts)


if __name__ == "__main__":
    main()
