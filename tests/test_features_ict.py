"""ICT detectors on small hand-labeled charts with known answers."""

import numpy as np
import pandas as pd
import pytest

from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError
from lab.features import ict


def bars(rows, start="2026-01-05T00:00Z", freq="1h"):
    """Bars from (open, high, low, close) tuples."""
    event = utc(pd.date_range(start, periods=len(rows), freq=freq))
    frame = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    frame.insert(0, AVAILABLE_AT, event + pd.Timedelta(freq))
    frame.insert(0, EVENT_TIME, event)
    return frame


def flags(series):
    return list(np.flatnonzero(series.to_numpy()))


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda b: b.drop(columns=["close"]), "missing columns"),
        (lambda b: b.assign(open=[np.nan, 1.0]), "missing prices"),
        (lambda b: b.iloc[::-1].reset_index(drop=True), "sorted"),
        (lambda b: b.assign(high=[0.5, 1.0]), "inconsistent"),
    ],
)
def test_validate_bars(mutate, message):
    with pytest.raises(DataError, match=message):
        ict.validate_bars(mutate(bars([(1, 1, 1, 1), (1, 1, 1, 1)])))


def test_atr_wilder():
    b = bars([(10, 11, 9, 10), (10, 12, 10, 11), (11, 11, 8, 9), (9, 10, 9, 10)])
    # True ranges: 2, 2, 3 (11 -> 8), 1. ATR(2): seed mean(2, 2) = 2, then (2 + 3) / 2, then (2.5 + 1) / 2.
    assert ict.atr(b, 2).tolist()[1:] == [2.0, 2.5, 1.75]
    assert np.isnan(ict.atr(b, 2).iloc[0])
    assert ict.atr(b.iloc[:1], 2).isna().all()


def test_swings_are_reported_on_the_confirming_bar():
    b = bars([(10, 11, 9, 10), (10, 13, 10, 12), (12, 12.5, 11, 11.5), (11.5, 12, 8, 11), (11, 12, 10, 11.5)])
    s = ict.swings(b, left=1, right=1)
    assert s["swing_high"].dropna().to_dict() == {2: 13.0}  # pivot bar 1, known at bar 2
    assert s.loc[2, "swing_high_pivot"] == 1
    assert s["swing_low"].dropna().to_dict() == {4: 8.0}
    assert s.loc[0, "swing_high_pivot"] == -1


def test_displacement_uses_prior_atr():
    calm = [(10, 10.5, 9.5, 10)] * 4
    b = bars([*calm, (10, 13, 10, 12.9), (12.9, 13, 9, 9.2)])
    d = ict.displacement(b, atr_mult=1.5, atr_n=3)
    assert flags(d["disp_up"]) == [4]
    assert flags(d["disp_down"]) == [5]


def test_fair_value_gaps():
    b = bars(
        [
            (10, 11, 9, 10.5),
            (10.5, 13, 10.5, 12.8),  # displacement
            (12.8, 14, 12, 13.5),  # low 12 > high[0] 11: bullish gap (11, 12)
            (13.5, 13.6, 11.5, 12),  # taps into the gap, doesn't fill it
            (12, 12.2, 10.8, 11),  # low 10.8 <= 11: filled
        ]
    )
    f = ict.fair_value_gaps(b)
    assert flags(f["fvg_bull_new"]) == [2]
    assert (f.loc[2, "fvg_bull_top"], f.loc[2, "fvg_bull_bottom"]) == (12.0, 11.0)
    assert f["fvg_active_bull_top"].tolist()[2:4] == [12.0, 12.0]  # tapped at bar 3 but not filled
    assert f.loc[3, "fvg_active_bull_bottom"] == 11.0
    assert np.isnan(f.loc[4, "fvg_active_bull_top"])

    bear = bars([(10, 11, 9, 9.5), (9.5, 9.5, 7, 7.2), (7.2, 8, 6, 6.5), (6.5, 7, 6, 6.8)])
    g = ict.fair_value_gaps(bear)
    assert flags(g["fvg_bear_new"]) == [2]  # high 8 < low[0] 9: gap (8, 9)
    assert (g.loc[2, "fvg_bear_top"], g.loc[2, "fvg_bear_bottom"]) == (9.0, 8.0)
    assert g.loc[3, "fvg_active_bear_top"] == 9.0


def test_fvg_size_filter():
    b = bars([(10, 11, 9, 10.5), (10.5, 13, 10.5, 12.8), (12.8, 14, 11.1, 13.5)])  # gap of 0.1
    assert ict.fair_value_gaps(b)["fvg_bull_new"].sum() == 1
    assert ict.fair_value_gaps(b, min_gap_atr=1.0, atr_n=2)["fvg_bull_new"].sum() == 0
    assert ict.fair_value_gaps(b, min_gap_atr=1.0, atr_n=20)["fvg_bull_new"].sum() == 0  # no ATR yet: no gaps


STRUCTURE_BARS = [
    (10, 11, 9, 10),
    (10, 13, 10, 12),  # pivot high 13
    (12, 12.5, 11, 11.5),  # confirms swing high 13
    (11.5, 12, 10.5, 11),  # pivot low 10.5
    (11, 14, 11, 13.8),  # confirms swing low; close 13.8 > 13: bullish BOS
    (13.8, 14.2, 13, 13.2),  # pivot high 14.2
    (13.2, 13.5, 10, 10.2),  # confirms it; close 10.2 < 10.5: bearish BOS against the trend = MSS
]


def test_market_structure():
    b = bars(STRUCTURE_BARS)
    m = ict.market_structure(b, ict.swings(b, 1, 1))
    assert flags(m["bos_up"]) == [4]
    assert not flags(m["mss_up"])  # first break: there was no prior trend to shift
    assert flags(m["bos_down"]) == [6]
    assert flags(m["mss_down"]) == [6]
    assert m["trend"].tolist() == [0, 0, 0, 0, 1, 1, -1]
    assert (m.loc[4, "break_level"], m.loc[6, "break_level"]) == (13.0, 10.5)


def test_liquidity_sweeps_and_equal_highs():
    b = bars(
        [
            (10, 11, 9, 10),
            (10, 12, 10, 11),  # pivot high 12
            (11, 11.5, 10.5, 11),  # confirms 12
            (11, 11.99, 10.8, 11),  # pivot high 11.99 (equal-ish)
            (11, 11.6, 10.6, 11),  # confirms 11.99
            (11, 12.5, 10.9, 11.5),  # wicks above both, closes below: sweep of equal highs
            (11.5, 11.7, 10.95, 11.2),
        ]
    )
    lq = ict.liquidity(b, ict.swings(b, 1, 1), tolerance_atr=1.0, atr_n=2)
    assert flags(lq["sweep_up"]) == [5]
    assert lq.loc[5, "sweep_up_level"] == 12.0
    assert lq.loc[5, "sweep_up_equal"] == 2
    assert lq.loc[4, "nearest_bsl"] == 11.99
    assert np.isnan(lq.loc[5, "nearest_bsl"])  # both levels taken by the sweep
    assert lq.loc[6, "nearest_bsl"] == 12.5  # the sweep candle's own high, confirmed as a swing at bar 6


def test_liquidity_breaks_are_not_sweeps_and_lows_mirror():
    b = bars(
        [
            (10, 11, 9, 10),
            (10, 10.5, 8, 9),  # pivot low 8
            (9, 10, 8.5, 9.5),  # confirms 8; pivot high 10.5? no
            (9.5, 9.6, 7.5, 8.2),  # wick below 8, close above: sell-side sweep
            (8.2, 12, 8.2, 11.9),  # closes above the earlier swing high: a break, not a sweep
        ]
    )
    s = ict.swings(b, 1, 1)
    lq = ict.liquidity(b, s)
    assert flags(lq["sweep_down"]) == [3]
    assert lq.loc[3, "sweep_down_level"] == 8.0
    assert lq.loc[3, "sweep_down_equal"] == 1
    assert not flags(lq["sweep_up"])
    assert lq.loc[2, "nearest_ssl"] == 8.0


def manual(n, **cols):
    frame = pd.DataFrame(index=range(n))
    for name, value in cols.items():
        frame[name] = value
    return frame


def test_order_blocks():
    b = bars(
        [
            (10, 10.5, 9.5, 10.2),
            (10.2, 10.3, 9.6, 9.8),  # last down-close candle before the move: OB 9.6..10.3
            (9.8, 12, 9.8, 11.9),  # bullish displacement
            (11.9, 12.5, 11.5, 12.4),  # BOS
            (12.4, 12.4, 9.9, 10.0),  # taps the OB, closes inside: still valid
            (10.0, 10.1, 9.0, 9.1),  # closes below 9.6: invalidated
        ]
    )
    n = len(b)
    structure = manual(n, bos_up=[False, False, False, True, False, False], bos_down=False)
    disp = manual(n, disp_up=[False, False, True, False, False, False], disp_down=False)
    ob = ict.order_blocks(b, structure, disp, lookback=3)
    assert ob["ob_bull_top"].tolist()[3:5] == [10.3, 10.3]
    assert ob.loc[3, "ob_bull_bottom"] == 9.6
    assert np.isnan(ob.loc[5, "ob_bull_top"])
    assert ob["ob_bull_top"].iloc[:3].isna().all()

    # A break with no displacement in the window makes no order block.
    no_disp = manual(n, disp_up=False, disp_down=False)
    assert ict.order_blocks(b, structure, no_disp)["ob_bull_top"].isna().all()


def test_bearish_order_block():
    b = bars(
        [
            (10, 10.5, 9.5, 10.2),  # up-close candle: OB 9.5..10.5
            (10.2, 10.2, 8, 8.1),  # bearish displacement
            (8.1, 8.5, 7.5, 7.6),  # BOS down
            (7.6, 10.6, 7.6, 10.6),  # closes above 10.5: invalidated
        ]
    )
    structure = manual(4, bos_up=False, bos_down=[False, False, True, False])
    disp = manual(4, disp_up=False, disp_down=[False, True, False, False])
    ob = ict.order_blocks(b, structure, disp, lookback=3)
    assert (ob.loc[2, "ob_bear_top"], ob.loc[2, "ob_bear_bottom"]) == (10.5, 9.5)
    assert np.isnan(ob.loc[3, "ob_bear_top"])
    # Displacement but no opposite candle before it: nothing.
    disp_first = manual(4, disp_up=False, disp_down=[True, False, False, False])
    assert ict.order_blocks(b, structure, disp_first, lookback=3)["ob_bear_top"].isna().all()


def test_ote_zone():
    b = bars([(10, 10, 9, 9.5), (9.5, 10, 9.5, 10), (10, 20, 10, 19), (19, 21, 18, 20), (20, 20, 8.5, 9)])
    n = len(b)
    swing = manual(n, swing_low=[np.nan, 9.0, np.nan, np.nan, np.nan], swing_high=np.nan)
    structure = manual(n, bos_up=[False, False, True, False, False], bos_down=False)
    z = ict.ote(b, structure, swing)
    # Leg 9 -> 20 at bar 2: range 11.
    assert z.loc[2, "ote_bull_top"] == pytest.approx(20 - 0.62 * 11)
    assert z.loc[2, "ote_bull_bottom"] == pytest.approx(20 - 0.79 * 11)
    assert z.loc[3, "ote_bull_sweet"] == pytest.approx(21 - 0.705 * 12)  # leg extends to 21
    assert np.isnan(z.loc[4, "ote_bull_top"])  # traded below the leg low
    assert np.isnan(z.loc[1, "ote_bull_top"])


def test_ote_bearish_and_reversal():
    b = bars([(20, 21, 20, 20.5), (20.5, 20.5, 10, 11), (11, 12, 9, 10), (10, 22, 10, 21.5)])
    swing = manual(4, swing_high=[21.0, np.nan, np.nan, np.nan], swing_low=np.nan)
    structure = manual(4, bos_up=False, bos_down=[False, True, False, False])
    z = ict.ote(b, structure, swing)
    # Leg 21 -> 10 at bar 1, extended to 9 at bar 2.
    assert z.loc[1, "ote_bear_bottom"] == pytest.approx(10 + 0.62 * 11)
    assert z.loc[2, "ote_bear_top"] == pytest.approx(9 + 0.79 * 12)
    assert np.isnan(z.loc[3, "ote_bear_top"])  # traded above the leg high


def test_ote_needs_a_prior_swing():
    b = bars([(10, 11, 9, 10)] * 3)
    swing = manual(3, swing_low=np.nan, swing_high=np.nan)
    structure = manual(3, bos_up=[False, True, False], bos_down=[False, False, True])
    assert ict.ote(b, structure, swing).isna().all().all()


def test_premium_discount():
    b = bars([(10, 11, 9, 10), (10, 12, 10, 11), (11, 11, 8, 9.5), (9.5, 11.5, 9.5, 11.5)])
    swing = manual(4, swing_high=[np.nan, 12.0, np.nan, np.nan], swing_low=[np.nan, np.nan, 8.0, np.nan])
    pd_ = ict.premium_discount(b, swing)
    assert np.isnan(pd_.loc[1, "range_position"])  # no low yet
    assert pd_.loc[3, "range_position"] == pytest.approx((11.5 - 8) / 4)
    assert pd_.loc[3, "in_premium"]
    assert not pd_.loc[2, "in_premium"]
    assert pd_.loc[2, "in_discount"]


def test_killzones_follow_new_york_dst():
    winter = bars([(1, 1, 1, 1)], start="2026-01-15T07:00Z")  # 02:00 EST
    summer = bars([(1, 1, 1, 1)], start="2026-07-15T06:00Z")  # 02:00 EDT
    for b in (winter, summer):
        kz = ict.killzones(b).iloc[0]
        assert kz["kz_london"]
        assert kz["ny_hour"] == 2
        assert not kz["kz_ny_am"]
    pm = ict.killzones(bars([(1, 1, 1, 1)] * 2, start="2026-01-15T18:00Z", freq="30min"))
    assert pm["kz_ny_pm"].tolist() == [False, True]  # 13:00 and 13:30 New York


def test_prior_day_levels():
    # 2026-01-05 00:00 UTC is 19:00 on Jan 4 in New York.
    b = bars(
        [(10, 12, 9, 11)] * 5 + [(11, 15, 7, 12)] * 24 + [(12, 13, 11, 12)] * 2, start="2026-01-05T00:00Z"
    )
    lv = ict.prior_day_levels(b)
    assert lv["pdh"].iloc[:5].isna().all()  # Jan 4 (NY) is the first day: no prior day
    assert lv.loc[5, "pdh"] == 12.0  # Jan 5 sees Jan 4's high
    assert lv.loc[30, "pdh"] == 15.0
    assert lv.loc[30, "pdl"] == 7.0


def test_ict_features_joins_everything():
    b = bars(STRUCTURE_BARS)
    f = ict.ict_features(b, ict.IctParams(swing_left=1, swing_right=1, atr_n=2))
    assert len(f) == len(b)
    assert {"atr", "swing_high", "bos_up", "fvg_bull_new", "sweep_up", "ob_bull_top", "ote_bull_top"} <= set(
        f.columns
    )
    assert {"range_position", "kz_london", "pdh", EVENT_TIME, AVAILABLE_AT} <= set(f.columns)
    assert f.columns.is_unique
    with pytest.raises(DataError):
        ict.ict_features(b.drop(columns=["high"]))
