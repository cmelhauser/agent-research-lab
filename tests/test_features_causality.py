"""Causality: every detector's row i must depend only on bars 0..i.

Truncation invariance: computing on the first k bars must reproduce the
full-history output for those rows exactly, at many cut points. And changing
everything after a cut must not change anything before it.
"""

import numpy as np
import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.features import ict

PARAMS = ict.IctParams(swing_left=2, swing_right=3, atr_n=10, ob_lookback=8)


def random_walk(n=1500, seed=7):
    """Trending, volatile bars with gaps, so every detector fires many times."""
    rng = np.random.default_rng(seed)
    steps = rng.standard_t(df=3, size=n) * 0.8 + np.sin(np.arange(n) / 90) * 0.3
    close = 100 + np.cumsum(steps)
    open_ = np.concatenate(([100.0], close[:-1])) + rng.normal(0, 0.3, n)
    high = np.maximum(open_, close) + rng.exponential(0.6, n)
    low = np.minimum(open_, close) - rng.exponential(0.6, n)
    event = utc(pd.date_range("2026-03-01T00:00Z", periods=n, freq="1h"))  # spans the March DST change
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + pd.Timedelta(hours=1),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
        }
    )


BARS = random_walk()


def detectors():
    def with_swings(fn):
        return lambda b: fn(b, ict.swings(b, PARAMS.swing_left, PARAMS.swing_right))

    def structure(b):
        return ict.market_structure(b, ict.swings(b, PARAMS.swing_left, PARAMS.swing_right))

    return {
        "atr": lambda b: ict.atr(b, PARAMS.atr_n).to_frame(),
        "swings": lambda b: ict.swings(b, PARAMS.swing_left, PARAMS.swing_right),
        "displacement": lambda b: ict.displacement(b, 1.2, PARAMS.atr_n),
        "fair_value_gaps": lambda b: ict.fair_value_gaps(b, 0.1, PARAMS.atr_n),
        "market_structure": structure,
        "liquidity": with_swings(lambda b, s: ict.liquidity(b, s, 0.2, PARAMS.atr_n)),
        "order_blocks": lambda b: ict.order_blocks(
            b, structure(b), ict.displacement(b, 1.2, PARAMS.atr_n), 8
        ),
        "ote": lambda b: ict.ote(b, structure(b), ict.swings(b, PARAMS.swing_left, PARAMS.swing_right)),
        "premium_discount": with_swings(ict.premium_discount),
        "killzones": ict.killzones,
        "prior_day_levels": ict.prior_day_levels,
        "ict_features": lambda b: ict.ict_features(b, PARAMS),
    }


CUTS = (5, 37, 200, 513, 777, 1001, 1499)


@pytest.mark.parametrize("name", list(detectors()))
def test_truncation_invariance(name):
    detector = detectors()[name]
    full = detector(BARS)
    assert len(full) == len(BARS)
    for cut in CUTS:
        assert_frame_equal(detector(BARS.iloc[:cut]), full.iloc[:cut], check_dtype=False, obj=f"{name}@{cut}")


@pytest.mark.parametrize("name", list(detectors()))
def test_future_changes_do_not_leak_into_the_past(name):
    detector = detectors()[name]
    cut = 800
    altered = BARS.copy()
    tail = slice(cut, None)
    for col in ("open", "high", "low", "close"):
        altered.loc[tail, col] = altered.loc[tail, col] * 1.7 + 25  # a wildly different future
    assert_frame_equal(detector(altered).iloc[:cut], detector(BARS).iloc[:cut], check_dtype=False)


def test_detectors_fire_on_the_random_walk():
    """Guards the two tests above against passing vacuously."""
    f = ict.ict_features(BARS, PARAMS)
    for col in ("bos_up", "bos_down", "mss_up", "fvg_bull_new", "fvg_bear_new", "sweep_up", "sweep_down"):
        assert f[col].sum() >= 5, col
    for col in ("ob_bull_top", "ob_bear_top", "ote_bull_top", "ote_bear_top", "pdh"):
        assert f[col].notna().sum() >= 20, col
