"""Binance archive: paths, checksum verification, header and timestamp-unit quirks."""

import pandas as pd
import pytest
from fakes import FakeClient, archive_routes, make_zip

from lab.data import binance
from lab.data.store import AVAILABLE_AT, EVENT_TIME
from lab.errors import DataError

SPOT_MS = (
    "1733011200000,96407.99,96672.49,96260.0,96340.6,532.95,"
    "1733014799999,51410648.79,154693,246.27,23756467.1,0\n"
)
SPOT_US = (
    "1735689600000000,93576.0,94509.42,93489.03,94401.14,755.99,"
    "1735693199999999,71068810.55,93525,421.08,39596777.77,0\n"
)
FUTURES = (
    "open_time,open,high,low,close,volume,close_time,quote_volume,count,taker_buy_volume,"
    "taker_buy_quote_volume,ignore\n"
    "1735689600000,93548.8,94449.2,93460.2,94363.6,5744.609,1735693199999,539615914.46,105263,3278.33,308056781.54,0\n"
)
FUNDING = "calc_time,funding_interval_hours,last_funding_rate\n1735689600015,8,0.00010000\n"


def test_archive_paths():
    assert binance.archive_path("spot", "klines", "BTCUSDT", "2024-01", "1h") == (
        "spot/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2024-01.zip"
    )
    assert binance.archive_path("um", "klines", "BTCUSDT", "2024-01-31", "4h") == (
        "futures/um/daily/klines/BTCUSDT/4h/BTCUSDT-4h-2024-01-31.zip"
    )
    assert binance.archive_path("um", "fundingRate", "BTCUSDT", "2024-01") == (
        "futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2024-01.zip"
    )


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("cm", "klines", "BTCUSD", "2024-01", "1h"), "market must be"),
        (("spot", "klines", "BTCUSDT", "2024-1", "1h"), "period must be"),
        (("spot", "klines", "BTCUSDT", "2024-01"), "need an interval"),
    ],
)
def test_archive_path_errors(args, message):
    with pytest.raises(DataError, match=message):
        binance.archive_path(*args)


def test_download_verifies_checksum():
    body = make_zip(FUNDING)
    good = FakeClient(archive_routes({"a/f.zip": body}))
    assert binance.download(good, "a/f.zip") == body

    def tampered(url, _params):
        return b"0" * 64 + b"  f.zip" if url.endswith(".CHECKSUM") else body

    with pytest.raises(DataError, match="checksum mismatch"):
        binance.download(FakeClient(tampered), "a/f.zip")
    with pytest.raises(DataError, match="checksum mismatch"):
        binance.download(FakeClient(lambda u, p: b"" if u.endswith(".CHECKSUM") else body), "a/f.zip")


def test_read_csv_handles_headers():
    no_header = binance.read_csv(make_zip(SPOT_MS), binance.KLINE_COLUMNS)
    with_header = binance.read_csv(make_zip(FUTURES), binance.KLINE_COLUMNS)
    assert list(no_header.columns) == list(with_header.columns) == binance.KLINE_COLUMNS
    assert len(no_header) == len(with_header) == 1
    assert list(binance.read_csv(make_zip(FUNDING)).columns) == [
        "calc_time",
        "funding_interval_hours",
        "last_funding_rate",
    ]


@pytest.mark.parametrize(
    ("archive", "columns", "message"),
    [
        (make_zip(SPOT_MS), None, "no header row"),
        (make_zip(FUNDING, names=("a.csv", "b.csv")), None, "expected one file"),
        (make_zip(FUNDING), binance.KLINE_COLUMNS, "expected 12 columns"),
    ],
    ids=["no-header", "two-files", "wrong-columns"],  # zip bytes carry a timestamp, so ids must be explicit
)
def test_read_csv_errors(archive, columns, message):
    with pytest.raises(DataError, match=message):
        binance.read_csv(archive, columns)


def test_epoch_units_are_detected_per_value():
    times = binance.epoch_to_utc(pd.Series([1735689600000, 1735689600000000]))
    assert times[0] == times[1] == pd.Timestamp("2025-01-01", tz="UTC")


def test_parse_klines_spans_unit_switch():
    raw = pd.concat(
        [binance.read_csv(make_zip(text), binance.KLINE_COLUMNS) for text in (SPOT_MS, SPOT_US)],
        ignore_index=True,
    )
    frame = binance.parse_klines(raw, "BTCUSDT", "spot", "1h")
    assert frame[EVENT_TIME].tolist() == [
        pd.Timestamp("2024-12-01", tz="UTC"),
        pd.Timestamp("2025-01-01", tz="UTC"),
    ]
    assert (frame[AVAILABLE_AT] - frame[EVENT_TIME] == pd.Timedelta(hours=1)).all()
    assert frame["trades"].tolist() == [154693, 93525]
    assert frame["market"].unique().tolist() == ["spot"]


def test_parse_funding():
    frame = binance.parse_funding(binance.read_csv(make_zip(FUNDING)), "BTCUSDT")
    assert frame[EVENT_TIME].iloc[0] == frame[AVAILABLE_AT].iloc[0]
    assert frame["funding_rate"].iloc[0] == pytest.approx(0.0001)
    assert frame["interval_hours"].iloc[0] == 8


def test_months():
    assert binance.months("2024-11", "2025-02") == ["2024-11", "2024-12", "2025-01", "2025-02"]
    with pytest.raises(DataError, match="invalid month range"):
        binance.months("2024-13", "2025-01")
    with pytest.raises(DataError, match="empty month range"):
        binance.months("2025-02", "2025-01")
