"""Timeframe scan on synthetic bars."""

import numpy as np
import pandas as pd
import pytest
from fakes import random_bars

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.errors import DataError
from lab.research import timeframe
from lab.research.split import HOLDOUT_START


def test_resample_aggregates_and_drops_incomplete_groups():
    bars = random_bars(10, start="2026-01-01T02:00Z")  # 02:00..11:00; the 4h groups are 00-03, 04-07, 08-11
    out = timeframe.resample_bars(bars, "4h", pd.Timedelta("1h"))
    assert out[EVENT_TIME].tolist() == [pd.Timestamp("2026-01-01T04:00Z"), pd.Timestamp("2026-01-01T08:00Z")]
    first = bars.iloc[2:6]
    row = out.iloc[0]
    assert row["open"] == first["open"].iloc[0]
    assert row["high"] == first["high"].max()
    assert row["low"] == first["low"].min()
    assert row["close"] == first["close"].iloc[-1]
    assert row["volume"] == pytest.approx(first["volume"].sum())
    assert row[AVAILABLE_AT] == first[AVAILABLE_AT].iloc[-1]


def make_store(tmp_path, n=3000):
    store = Store(tmp_path)
    for name, freq in (("1h", "1h"), ("15m", "15min")):
        store.write(
            f"binance/spot/klines/BTCUSDT/{name}",
            random_bars(n, start="2024-10-01T00:00Z", freq=freq),
            [EVENT_TIME],
        )
    return store


def test_load_bars(tmp_path):
    store = make_store(tmp_path)
    assert len(timeframe.load_bars(store, "15m")) == 3000
    daily = timeframe.load_bars(store, "1d")
    assert daily[EVENT_TIME].dt.hour.eq(0).all()
    assert (
        len(timeframe.load_bars(store, "4h")) == 3000 // 4 - 1 or len(timeframe.load_bars(store, "4h")) >= 700
    )
    with pytest.raises(DataError, match="unknown timeframe"):
        timeframe.load_bars(store, "2h")


def test_forward_log_return():
    out = timeframe.forward_log_return(pd.Series([1.0, 2.0, 4.0]), 1)
    assert out.iloc[:2].tolist() == pytest.approx([np.log(2), np.log(2)])
    assert np.isnan(out.iloc[2])


def test_scan_never_touches_the_holdout():
    bars = random_bars(3000, start="2024-10-01T00:00Z")
    changed = bars.copy()
    late = changed[EVENT_TIME] >= HOLDOUT_START
    changed.loc[late, ["open", "high", "low", "close"]] *= 3.0
    assert late.sum() > 100
    a = timeframe.scan_timeframe(bars, "1h", cost_bps=20)
    b = timeframe.scan_timeframe(changed, "1h", cost_bps=20)
    pd.testing.assert_frame_equal(a, b)
    assert set(a["horizon"]) == set(timeframe.HORIZONS)
    assert len(a) == 9 * len(timeframe.HORIZONS)


def test_scan_and_summarize(tmp_path):
    store = make_store(tmp_path)
    table = timeframe.scan(store, ("15m", "1h"), cost_bps=20)
    assert set(table["timeframe"]) == {"15m", "1h"}
    assert table["q"].between(0, 1).all()
    assert (table["q"] >= table["p"] - 1e-12).all()
    summary = timeframe.summarize(table)
    assert summary["timeframe"].tolist() == ["15m", "1h"]
    assert (summary["tests"] == 27).all()
    for _, row in summary.iterrows():
        part = table[table["timeframe"] == row["timeframe"]]
        survivors = part[part["q"] < 0.05]
        assert row["significant"] == len(survivors)
        if len(survivors):
            assert row["best_net_bps"] == survivors["net_bps"].max()
            assert "h=" in row["best"]
        else:
            assert np.isnan(row["best_net_bps"])
            assert row["best"] == "none"
    fired = table[table["events"] > 0]
    assert (fired["net_bps"] == fired["edge_bps"] - 20).all()
    assert (table[table["events"] == 0]["net_bps"] == 0).all()


def handmade(rows):
    columns = ["timeframe", "signal", "horizon", "events", "ic", "p", "edge_bps", "net_bps", "hit_rate", "q"]
    return pd.DataFrame(rows, columns=columns)


def test_summarize_ignores_insignificant_edges():
    table = handmade(
        [
            ["1h", "bos", 1, 50, 0.04, 0.001, 30.0, 10.0, 0.5, 0.01],
            ["1h", "mss", 4, 20, 0.01, 0.9, 500.0, 480.0, 0.6, 0.9],  # big but not significant
            ["4h", "fvg_new", 1, 20, 0.01, 0.9, 500.0, 480.0, 0.6, 0.9],
        ]
    )
    summary = timeframe.summarize(table).set_index("timeframe")
    assert summary.loc["1h", "best"] == "bos h=1"
    assert summary.loc["1h", "best_net_bps"] == 10.0
    assert summary.loc["4h", "best"] == "none"
    assert summary.loc["4h", "significant"] == 0
