"""Coinbase fetchers: candle pagination and closed-bar filtering, perpetual snapshots."""

import math
from datetime import UTC, datetime

import pandas as pd
import pytest
from fakes import FakeClient

from lab.data import coinbase
from lab.data.store import AVAILABLE_AT, EVENT_TIME
from lab.errors import DataError

H = 3600
START = datetime(2026, 1, 1, tzinfo=UTC)


def epoch(hours_after_start):
    return int(START.timestamp()) + hours_after_start * H


def candle_route(url, params):
    assert url.endswith("/products/BTC-USD/candles")
    first = int(pd.Timestamp(params["start"]).timestamp())
    last = int(pd.Timestamp(params["end"]).timestamp())
    # Coinbase aligns buckets to the granularity, returns newest first, and
    # includes a bucket starting exactly at the end boundary.
    newest, oldest = last - last % H, first + (-first) % H
    return [[t, 1, 3, 2, 2.5, 10] for t in range(newest, oldest - 1, -H)]


def test_spot_candles_paginates_and_keeps_closed_bars_in_range():
    client = FakeClient(candle_route)
    end = datetime(2026, 1, 14, 0, tzinfo=UTC)  # 312 hours: two pages
    now = datetime(2026, 1, 13, 22, 30, tzinfo=UTC)  # bars from 22:00 on are still open
    frame = coinbase.spot_candles(client, coinbase.CandleRequest("BTC-USD", H, START, end), now)
    assert len(client.calls) == 2
    assert frame[EVENT_TIME].is_unique
    assert frame[EVENT_TIME].iloc[0] == pd.Timestamp(START)
    assert frame[AVAILABLE_AT].max() <= pd.Timestamp(now)
    assert len(frame) == 310  # 00:00 day 1 through 21:00 on Jan 13
    assert (frame[AVAILABLE_AT] - frame[EVENT_TIME] == pd.Timedelta(hours=1)).all()
    assert list(frame.columns[:4]) == [EVENT_TIME, AVAILABLE_AT, "product", "granularity"]
    assert client.calls[0][1]["start"] == "2026-01-01T00:00:00Z"


def test_spot_candles_rejects_misaligned_buckets():
    end = datetime(2026, 1, 2, tzinfo=UTC)
    with pytest.raises(DataError, match="not aligned"):
        coinbase.spot_candles(
            FakeClient(lambda u, p: [[epoch(0) + 60, 1, 1, 1, 1, 1]]),
            coinbase.CandleRequest("BTC-USD", H, START, end),
            end,
        )


def test_spot_candles_empty_and_errors():
    end = datetime(2026, 1, 2, tzinfo=UTC)
    assert coinbase.spot_candles(
        FakeClient(lambda u, p: []), coinbase.CandleRequest("BTC-USD", H, START, end), end
    ).empty
    with pytest.raises(DataError, match="granularity"):
        coinbase.spot_candles(
            FakeClient(candle_route), coinbase.CandleRequest("BTC-USD", 120, START, end), end
        )
    with pytest.raises(DataError, match="start must be before end"):
        coinbase.spot_candles(FakeClient(candle_route), coinbase.CandleRequest("BTC-USD", H, end, START), end)
    with pytest.raises(DataError, match="unexpected response"):
        coinbase.spot_candles(
            FakeClient(lambda u, p: {"message": "bad"}), coinbase.CandleRequest("BTC-USD", H, START, end), end
        )


PRODUCT = {
    "product_id": "BIP-20DEC30-CDE",
    "price": "83355",
    "mid_market_price": "83370",
    "future_product_details": {
        "funding_rate": "0.000011",
        "funding_time": "2026-10-11T15:00:00Z",
        "funding_interval": "3600s",
        "open_interest": "169607",
        "index_price": "83342.08",
        "contract_size": "0.01",
    },
}


def test_perp_snapshot():
    now = datetime(2026, 10, 11, 14, 52, tzinfo=UTC)
    row = coinbase.perp_snapshot(FakeClient(lambda u, p: PRODUCT), now).iloc[0]
    assert row[EVENT_TIME] == row[AVAILABLE_AT] == pd.Timestamp(now)
    assert row["funding_rate"] == pytest.approx(0.000011)
    assert row["funding_time"] == pd.Timestamp("2026-10-11T15:00Z")
    assert row["open_interest"] == 169607
    assert row["product"] == coinbase.BTC_PERP


def test_perp_snapshot_blank_fields():
    sparse = {"price": "", "future_product_details": {"funding_rate": "", "funding_time": None}}
    row = coinbase.perp_snapshot(FakeClient(lambda u, p: sparse), START).iloc[0]
    assert math.isnan(row["price"])
    assert math.isnan(row["funding_rate"])
    assert pd.isna(row["funding_time"])
    assert row["funding_interval"] == ""


@pytest.mark.parametrize("body", [{"product_id": "x"}, ["not", "a", "dict"]])
def test_perp_snapshot_rejects_non_futures(body):
    with pytest.raises(DataError, match="no future_product_details"):
        coinbase.perp_snapshot(FakeClient(lambda u, p: body), START)
