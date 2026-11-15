"""Order-book, option and liquidation snapshots: parsing, errors and the recorder wiring (offline)."""

from datetime import UTC, datetime

import pytest
from conftest import lab
from fakes import FakeClient

from lab.cli import EXIT_ERROR, EXIT_OK
from lab.data import cli as data_cli
from lab.data import microstructure as m
from lab.data.store import Store
from lab.errors import DataError

NOW = datetime(2026, 1, 3, 0, 30, tzinfo=UTC)

BOOK = {
    "bids": [["99.99", "10", 1], ["99.95", "20", 2], ["99.50", "30", 3], ["98.00", "40", 4]],
    "asks": [["100.01", "5", 1], ["100.05", "10", 2], ["100.50", "15", 3], ["102.00", "20", 4]],
}
OPTIONS = {
    "result": [
        {"instrument_name": "BTC-27NOV26-70000-P", "open_interest": 100.0, "volume": 4.0, "mark_iv": 40.0},
        {"instrument_name": "BTC-27NOV26-90000-C", "open_interest": 300.0, "volume": 8.0, "mark_iv": 60.0},
    ]
}
LIQ = {
    "code": "0",
    "data": [
        {
            "details": [
                {
                    "ts": "1767400000000",
                    "side": "buy",
                    "posSide": "short",
                    "bkPx": "82000.5",
                    "sz": "0.3",
                    "bkLoss": "0",
                },
                {
                    "ts": "1767400100000",
                    "side": "sell",
                    "posSide": "long",
                    "bkPx": "81000",
                    "sz": "1.5",
                    "bkLoss": "2",
                },
            ]
        },
        {"details": []},
    ],
}


def test_the_book_snapshot_measures_spread_depth_and_imbalance():
    frame = m.book_snapshot(FakeClient(lambda u, p: BOOK), NOW, "BTC-USD")
    row = frame.iloc[0]
    assert row["best_bid"] == pytest.approx(99.99)
    assert row["best_ask"] == pytest.approx(100.01)
    assert row["spread_bps"] == pytest.approx(0.02 / 100.0 * 1e4)
    assert row["bid_depth_10bps_usd"] == pytest.approx(99.99 * 10 + 99.95 * 20)  # within 10 bps of 100.00
    assert row["ask_depth_10bps_usd"] == pytest.approx(100.01 * 5 + 100.05 * 10)
    assert row["bid_depth_100bps_usd"] >= row["bid_depth_50bps_usd"] >= row["bid_depth_10bps_usd"]
    assert -1.0 <= row["imbalance_50bps"] <= 1.0
    assert frame["event_time"].iloc[0] == frame["available_at"].iloc[0]
    for broken in ({}, {"bids": [], "asks": [["1", "1", 1]]}, "nope"):
        with pytest.raises(DataError, match="coinbase book"):
            m.book_snapshot(FakeClient(lambda u, p, b=broken: b), NOW, "BTC-USD")


def test_a_book_with_no_depth_near_the_mid_has_no_imbalance():
    far = {"bids": [["90", "1", 1]], "asks": [["110", "1", 1]]}
    row = m.book_snapshot(FakeClient(lambda u, p: far), NOW, "BTC-USD").iloc[0]
    assert row["bid_depth_10bps_usd"] == 0.0
    assert row["imbalance_50bps"] != row["imbalance_50bps"]  # NaN


def test_the_option_snapshot_sums_by_side_and_weights_volatility_by_open_interest():
    row = m.option_snapshot(FakeClient(lambda u, p: OPTIONS), NOW, "BTC").iloc[0]
    assert (row["oi_call"], row["oi_put"]) == (300.0, 100.0)
    assert row["put_call_oi"] == pytest.approx(100 / 300)
    assert row["put_call_volume"] == pytest.approx(0.5)
    assert row["iv_oi_weighted"] == pytest.approx((40 * 100 + 60 * 300) / 400)
    assert row["instruments"] == 2
    no_calls = {"result": [OPTIONS["result"][0]]}
    assert m.option_snapshot(FakeClient(lambda u, p: no_calls), NOW, "BTC").iloc[0]["put_call_oi"] != 0
    zero = {"result": [{"instrument_name": "X-P", "open_interest": 0.0, "volume": 0.0, "mark_iv": 50.0}]}
    assert m.option_snapshot(FakeClient(lambda u, p: zero), NOW, "BTC").iloc[0]["iv_oi_weighted"] != 1.0
    for broken in ({}, {"result": []}, []):
        with pytest.raises(DataError, match="deribit"):
            m.option_snapshot(FakeClient(lambda u, p, b=broken: b), NOW, "BTC")


def test_liquidations_become_one_row_per_fill_and_empty_responses_are_empty_frames():
    frame = m.liquidations(FakeClient(lambda u, p: LIQ), NOW, "BTC-USDT")
    assert len(frame) == 2
    assert frame["price"].tolist() == [82000.5, 81000.0]
    assert frame["event_time"].iloc[0] < frame["available_at"].iloc[0]
    empty = m.liquidations(FakeClient(lambda u, p: {"code": "0", "data": []}), NOW, "BTC-USDT")
    assert empty.empty
    assert list(empty.columns) == list(frame.columns)
    for broken in ({"code": "1", "msg": "x"}, "nope"):
        with pytest.raises(DataError, match="okx liquidations"):
            m.liquidations(FakeClient(lambda u, p, b=broken: b), NOW, "BTC-USDT")
    assert m.number(None) != m.number(None)
    assert m.number("2.5") == 2.5


OKX_FUNDING = {
    "code": "0",
    "data": [
        {"fundingTime": "1794758400000", "fundingRate": "0.0001", "realizedRate": "0.00012"},
        {"fundingTime": "1794729600000", "fundingRate": "-0.00005", "realizedRate": "-0.00005"},
    ],
}


def test_okx_funding_is_one_row_per_settlement_known_at_settlement():
    frame = m.okx_funding(FakeClient(lambda u, p: OKX_FUNDING), NOW, "BTC-USDT")
    assert frame["funding_rate"].tolist() == [0.0001, -0.00005]
    assert frame["realized_rate"].tolist() == [0.00012, -0.00005]
    assert (frame["available_at"] >= frame["event_time"]).all()
    future = {
        "code": "0",
        "data": [{"fundingTime": "4102444800000", "fundingRate": "0", "realizedRate": "0"}],
    }
    late = m.okx_funding(FakeClient(lambda u, p: future), NOW, "BTC-USDT")
    assert late["available_at"].iloc[0] == late["event_time"].iloc[0]  # a stamp after our clock is seen then
    empty = m.okx_funding(FakeClient(lambda u, p: {"code": "0", "data": []}), NOW, "BTC-USDT")
    assert empty.empty
    assert list(empty.columns) == list(frame.columns)
    for broken in ({"code": "1", "msg": "x"}, "nope"):
        with pytest.raises(DataError, match="okx funding"):
            m.okx_funding(FakeClient(lambda u, p, b=broken: b), NOW, "BTC-USDT")


def routes(url, _params):
    if "/book" in url:
        return BOOK
    if "deribit" in url:
        return OPTIONS
    if "liquidation" in url:
        return LIQ
    if "funding-rate-history" in url:
        return OKX_FUNDING
    raise DataError(f"unrouted {url}")


@pytest.fixture
def wired(monkeypatch):
    monkeypatch.setattr(data_cli, "make_client", lambda: FakeClient(routes))
    monkeypatch.setattr(data_cli, "now", lambda: NOW)


@pytest.mark.usefixtures("wired")
def test_each_command_records_every_product_and_the_record_runner_includes_them(tmp_path, capsys):
    for command in ("coinbase-book", "deribit-options", "okx-liquidations", "okx-funding"):
        assert lab(tmp_path, "data", command) == EXIT_OK
    manifest = Store(tmp_path / "data").manifest()
    assert {
        "coinbase/book/BTC-USD",
        "coinbase/book/ETH-USD",
        "deribit/options/BTC",
        "deribit/options/ETH",
    } <= set(manifest)
    assert {"okx/liquidations/BTC-USDT", "okx/liquidations/ETH-USDT"} <= set(manifest)
    assert manifest["okx/liquidations/BTC-USDT"]["rows"] == 2
    assert manifest["okx/funding/ETH-USDT"]["rows"] == 2
    capsys.readouterr()
    assert (
        lab(tmp_path, "data", "coinbase-book") == EXIT_OK
    )  # recorded again at the same instant: no duplicates
    assert Store(tmp_path / "data").manifest()["coinbase/book/BTC-USD"]["rows"] == 1


def test_one_failing_source_is_reported_but_does_not_stop_the_others(tmp_path, monkeypatch, capsys):
    def flaky(url, params):
        if "deribit" in url:
            raise DataError("down")
        return routes(url, params)

    monkeypatch.setattr(data_cli, "make_client", lambda: FakeClient(flaky))
    monkeypatch.setattr(data_cli, "now", lambda: NOW)
    assert lab(tmp_path, "data", "deribit-options") == EXIT_ERROR
    assert "BTC: " in capsys.readouterr().err
    assert lab(tmp_path, "data", "okx-liquidations") == EXIT_OK
    assert data_cli.cmd_record  # the runner lists them in RECORDERS
    assert {data_cli.cmd_coinbase_book, data_cli.cmd_deribit_options, data_cli.cmd_okx_liquidations} <= set(
        data_cli.RECORDERS
    )


def test_a_liquidation_stamped_after_our_clock_is_not_lost(tmp_path):
    ahead = {
        "code": "0",
        "data": [
            {
                "details": [
                    {
                        "ts": str(int(NOW.timestamp() * 1000) + 800),
                        "side": "buy",
                        "sz": "1",
                        "bkPx": "9",
                        "bkLoss": "0",
                    }
                ]
            }
        ],
    }
    frame = m.liquidations(FakeClient(lambda u, p: ahead), NOW, "BTC-USDT")
    assert (
        frame["available_at"] >= frame["event_time"]
    ).all()  # a fill in the instant after the stamp is seen when it happened
    Store(tmp_path / "data").write(
        "okx/liquidations/BTC-USDT", frame, m.LIQUIDATION_KEY
    )  # validation accepts it
