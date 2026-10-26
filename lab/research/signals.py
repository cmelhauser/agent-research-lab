"""Directional signals derived from the ICT detectors.

Each signal is +1 (bullish), -1 (bearish) or 0 (nothing) per bar, using only
what the detectors knew at that bar's close. Whether a signal *continues* or
*reverses* is left to the sign of its measured IC; nothing is assumed here.
"""

from __future__ import annotations

import pandas as pd


def _inside(close: pd.Series, bottom: pd.Series, top: pd.Series) -> pd.Series:
    """1 where the close lies between the bottom and the top, else 0."""
    return ((close >= bottom) & (close <= top)).astype(int)


def direction_signals(features: pd.DataFrame, close: pd.Series) -> pd.DataFrame:
    """One column per ICT concept, aligned with `features`."""
    f = features
    return pd.DataFrame(
        {
            "sweep_down_minus_up": f["sweep_down"].astype(int) - f["sweep_up"].astype(int),
            "bos": f["bos_up"].astype(int) - f["bos_down"].astype(int),
            "mss": f["mss_up"].astype(int) - f["mss_down"].astype(int),
            "fvg_new": f["fvg_bull_new"].astype(int) - f["fvg_bear_new"].astype(int),
            "displacement": f["disp_up"].astype(int) - f["disp_down"].astype(int),
            "order_block": _inside(close, f["ob_bull_bottom"], f["ob_bull_top"])
            - _inside(close, f["ob_bear_bottom"], f["ob_bear_top"]),
            "ote": _inside(close, f["ote_bull_bottom"], f["ote_bull_top"])
            - _inside(close, f["ote_bear_bottom"], f["ote_bear_top"]),
            "discount_minus_premium": f["in_discount"].astype(int) - f["in_premium"].astype(int),
            "trend": f["trend"].astype(int),
        },
        index=features.index,
    )
