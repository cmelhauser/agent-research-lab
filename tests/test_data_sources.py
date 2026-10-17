"""Part-2 sources: INTX funding, Binance metrics, DefiLlama, CoinMetrics, CoinGecko, FRED."""

import math
from datetime import UTC, datetime

import pandas as pd
import pytest
from fakes import FakeClient, make_zip

from lab.data import binance, coinbase, macro, market
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc, validate
from lab.errors import DataError

NOW = datetime(2026, 10, 12, 2, 0, tzinfo=UTC)


def test_utc_accepts_mixed_iso_forms():
    times = utc(["2026-10-01T09:00:00Z", "2023-05-23T10:57:49.383Z", "2025-01-01 00:05:00", None])
    assert times[1] == pd.Timestamp("2023-05-23T10:57:49.383Z")
    assert pd.isna(times[3])


def intx_rows(start_hour, count):
    base = pd.Timestamp("2026-01-01T00:00Z")
    return [
        {
            "funding_rate": "0.0001",
            "mark_price": "80000",
            "event_time": (base + pd.Timedelta(hours=start_hour - i)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        }
        for i in range(count)
    ]


def intx_route(total):
    """Newest-first pages over `total` hourly rows ending at hour total-1."""

    def route(_url, params):
        offset, limit = params["result_offset"], params["result_limit"]
        remaining = max(0, min(limit, total - offset))
        return {"results": intx_rows(total - 1 - offset, remaining)}

    return route


def test_intx_funding_full_history_pages():
    client = FakeClient(intx_route(1200))
    frame = coinbase.intx_funding(client)
    assert len(client.calls) == 3
    assert len(frame) == 1200
    assert frame[EVENT_TIME].is_monotonic_increasing
    validate(frame, coinbase.INTX_KEY)


def test_intx_funding_incremental_stops_early():
    client = FakeClient(intx_route(5000))
    since = pd.Timestamp("2026-01-01T00:00Z") + pd.Timedelta(hours=4990)
    frame = coinbase.intx_funding(client, since=since.to_pydatetime())
    assert len(client.calls) == 1
    assert len(frame) == 10


def test_intx_funding_bad_response():
    with pytest.raises(DataError, match="unexpected response"):
        coinbase.intx_funding(FakeClient(lambda u, p: {"error": "x"}))
    with pytest.raises(DataError, match="unexpected response"):
        coinbase.intx_funding(FakeClient(lambda u, p: ["x"]))


METRICS = (
    "create_time,symbol,sum_open_interest,sum_open_interest_value,count_toptrader_long_short_ratio,"
    "sum_toptrader_long_short_ratio,count_long_short_ratio,sum_taker_long_short_vol_ratio\n"
    "2025-01-01 00:00:00,BTCUSDT,91253.336,8545728911.06,1.81,2.11,1.82,0.76\n"
)


def test_parse_metrics():
    frame = binance.parse_metrics(binance.read_csv(make_zip(METRICS)), "BTCUSDT")
    row = frame.iloc[0]
    assert row[EVENT_TIME] == pd.Timestamp("2025-01-01", tz="UTC")
    assert row[AVAILABLE_AT] - row[EVENT_TIME] == pd.Timedelta(minutes=5)
    assert row["open_interest"] == pytest.approx(91253.336)
    assert binance.archive_path("um", "metrics", "BTCUSDT", "2025-01-01") == (
        "futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-2025-01-01.zip"
    )


def test_days():
    assert binance.days("2024-12-31", "2025-01-02") == ["2024-12-31", "2025-01-01", "2025-01-02"]
    with pytest.raises(DataError, match="invalid day range"):
        binance.days("2025-02-30", "2025-03-01")
    with pytest.raises(DataError, match="empty day range"):
        binance.days("2025-01-02", "2025-01-01")


def test_stablecoin_supply():
    body = [
        {"date": "1511913600", "totalCirculatingUSD": {"peggedUSD": 110105}},
        {"date": "1791763200", "totalCirculatingUSD": {"peggedUSD": 3.0e11, "peggedEUR": 7.0e8}},
        {"date": "1791849600"},
    ]
    frame = market.stablecoin_supply(FakeClient(lambda u, p: body))
    assert frame["supply_usd"].tolist() == [110105.0, 3.007e11, 0.0]
    assert (frame[AVAILABLE_AT] - frame[EVENT_TIME] == pd.Timedelta(days=1)).all()
    with pytest.raises(DataError, match="defillama"):
        market.stablecoin_supply(FakeClient(lambda u, p: {"error": 1}))


def test_one_coin_is_requested_by_its_id():
    seen = []

    def respond(_url, params):
        seen.append(params)
        return [{"date": "1511913600", "totalCirculatingUSD": {"peggedUSD": 2.0}}]

    market.stablecoin_supply(FakeClient(respond))
    market.stablecoin_supply(FakeClient(respond), market.USDC_ID)
    assert seen == [None, {"stablecoin": "2"}]


def test_market_caps_follows_pages():
    pages = {
        "first": {
            "data": [{"asset": "btc", "time": "2026-10-10T00:00:00.000000000Z", "CapMrktCurUSD": "1.6e12"}],
            "next_page_url": "https://cm.test/next",
        },
        "next": {
            "data": [
                {"asset": "eth", "time": "2026-10-10T00:00:00.000000000Z", "CapMrktCurUSD": "3.0e11"},
                {"asset": "eth", "time": "2026-10-11T00:00:00.000000000Z", "CapMrktCurUSD": ""},
            ]
        },
    }
    client = FakeClient(lambda url, params: pages["next" if url.endswith("/next") else "first"])
    frame = market.market_caps(client, ["btc", "eth"], "2026-10-01")
    assert frame["asset"].tolist() == ["btc", "eth"]
    assert client.calls[0][1]["assets"] == "btc,eth"
    assert client.calls[1][1] is None
    with pytest.raises(DataError, match="coinmetrics"):
        market.market_caps(FakeClient(lambda u, p: []), ["btc"], "2026-10-01")


def test_onchain_metrics_keep_columns_lag_and_drop_empty_days():
    body = {
        "data": [
            {
                "asset": "btc",
                "time": "2026-10-01T00:00:00.000000000Z",
                "AdrActCnt": "650000",
                "CapMVRVCur": "1.8",
            },
            {"asset": "btc", "time": "2026-10-02T00:00:00.000000000Z", "AdrActCnt": "", "HashRate": "9.1e8"},
            {"asset": "btc", "time": "2026-10-03T00:00:00.000000000Z"},
        ]
    }
    client = FakeClient(lambda u, p: body)
    frame = market.onchain_metrics(client, "2026-10-01")
    assert len(frame) == 2  # the third day has no data at all
    assert set(market.ONCHAIN_METRICS.values()) <= set(frame.columns)
    assert frame["active_addresses"].iloc[0] == 650000
    assert math.isnan(frame["active_addresses"].iloc[1])
    assert frame["hash_rate"].iloc[1] == pytest.approx(9.1e8)
    assert (frame[AVAILABLE_AT] - frame[EVENT_TIME] == pd.Timedelta(days=2)).all()
    assert client.calls[0][1]["assets"] == "btc"
    assert "CapMVRVCur" in client.calls[0][1]["metrics"]
    validate(frame, market.ONCHAIN_KEY)
    with pytest.raises(DataError, match="coinmetrics"):
        market.onchain_metrics(FakeClient(lambda u, p: {"error": 1}), "2026-10-01")


def test_coingecko_global():
    body = {
        "data": {
            "total_market_cap": {"usd": 2.8e12},
            "total_volume": {"usd": 9.0e10},
            "market_cap_percentage": {"btc": 59.57, "eth": 11.02},
            "updated_at": 1791771593,
        }
    }
    row = market.coingecko_global(FakeClient(lambda u, p: body), NOW).iloc[0]
    assert row[EVENT_TIME] == row[AVAILABLE_AT] == pd.Timestamp(NOW)
    assert row["btc_dominance_pct"] == pytest.approx(59.57)
    no_shares = {"data": {**body["data"], "market_cap_percentage": None}}
    assert math.isnan(
        market.coingecko_global(FakeClient(lambda u, p: no_shares), NOW).iloc[0]["eth_dominance_pct"]
    )
    with pytest.raises(DataError, match="coingecko"):
        market.coingecko_global(FakeClient(lambda u, p: {"status": "rate limited"}), NOW)


def fred_route(vintages, observations_for):
    """Fake FRED: paged vintage dates, and observations per real-time window."""

    def route(url, params):
        if url == macro.VINTAGES_API:
            offset, limit = params["offset"], params["limit"]
            return {"count": len(vintages), "vintage_dates": vintages[offset : offset + limit]}
        return {"observations": observations_for(params["realtime_start"], params["realtime_end"])}

    return route


def test_fred_first_releases():
    def observations(_start, _end):
        return [
            {"date": "2026-08-01", "realtime_start": "2026-09-11", "value": "321.5"},
            {"date": "2026-09-01", "realtime_start": "2026-10-10", "value": "."},
            # A holiday placeholder published the business day before its date.
            {"date": "2026-09-07", "realtime_start": "2026-09-04", "value": "20.1"},
        ]

    client = FakeClient(fred_route(["2026-09-11", "2026-10-10"], observations))
    frame = macro.fred_series(client, "CPIAUCSL", " k3y \n")  # stray whitespace from pasting is stripped
    holiday = frame[frame[EVENT_TIME] == pd.Timestamp("2026-09-07", tz="UTC")].iloc[0]
    assert holiday[AVAILABLE_AT] == pd.Timestamp(
        "2026-09-08", tz="UTC"
    )  # its own date + 1, not the release + 1
    frame = frame[frame[EVENT_TIME] != pd.Timestamp("2026-09-07", tz="UTC")].reset_index(drop=True)
    assert len(frame) == 1
    assert frame[AVAILABLE_AT].iloc[0] == pd.Timestamp("2026-09-12", tz="UTC")
    assert frame[EVENT_TIME].iloc[0] == pd.Timestamp("2026-08-01", tz="UTC")
    params = client.calls[-1][1]
    assert params["output_type"] == 4
    assert params["api_key"] == "k3y"
    assert (params["realtime_start"], params["realtime_end"]) == ("2026-09-11", "2026-10-10")
    validate(frame, macro.FRED_KEY)


def test_fred_windows_vintages_and_keeps_earliest_release(monkeypatch):
    monkeypatch.setattr(macro, "MAX_VINTAGES", 2)
    monkeypatch.setattr(macro, "VINTAGE_PAGE", 3)
    vintages = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"]
    windows = []

    def observations(start, end):
        windows.append((start, end))
        # The 01-02 value is first released in window 1; a revision shows up again later.
        if start == "2026-01-02":
            return [{"date": "2026-01-02", "realtime_start": "2026-01-02", "value": "1.0"}]
        return [
            {"date": "2026-01-02", "realtime_start": "2026-01-06", "value": "9.9"},
            {"date": start, "realtime_start": start, "value": "2.0"},
        ]

    client = FakeClient(fred_route(vintages, observations))
    frame = macro.fred_series(client, "DGS10", "k")
    assert windows == [
        ("2026-01-02", "2026-01-05"),
        ("2026-01-06", "2026-01-07"),
        ("2026-01-08", "2026-01-08"),
    ]
    assert len([c for c in client.calls if c[0] == macro.VINTAGES_API]) == 2  # 5 dates in pages of 3
    first = frame[frame[EVENT_TIME] == pd.Timestamp("2026-01-02", tz="UTC")].iloc[0]
    assert first["value"] == 1.0
    assert frame[EVENT_TIME].is_monotonic_increasing


def test_fred_errors():
    with pytest.raises(DataError, match="needs an API key"):
        macro.fred_series(FakeClient(lambda u, p: {}), "DGS10", "  ")
    bad_key = {
        "error_code": 400,
        "error_message": "Bad Request. The value for variable api_key is not registered.",
    }
    with pytest.raises(DataError, match="not registered"):
        macro.fred_series(FakeClient(lambda u, p: bad_key), "DGS10", "k")
    with pytest.raises(DataError, match="unexpected response"):
        macro.fred_series(FakeClient(lambda u, p: ["x"]), "DGS10", "k")
    with pytest.raises(DataError, match="no vintage dates"):
        macro.fred_series(FakeClient(fred_route([], lambda s, e: [])), "NOPE", "k")
