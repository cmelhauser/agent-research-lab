"""`lab data` commands end to end, offline."""

import json
import os
from datetime import UTC, datetime

import pytest
from conftest import lab
from fakes import FakeClient, archive_routes, make_zip
from test_data_binance import FUNDING, FUTURES, SPOT_MS
from test_data_coinbase import PRODUCT, candle_route
from test_data_microstructure import BOOK, LIQ, OKX_FUNDING, OPTIONS
from test_data_sources import METRICS, intx_rows

from lab.cli import EXIT_ERROR, EXIT_OK
from lab.data import cli as data_cli
from lab.data.http import HttpClient
from lab.data.store import Store

NOW = datetime(2026, 1, 3, 0, 30, tzinfo=UTC)


@pytest.fixture
def offline(monkeypatch):
    """Route every fetch to fakes and freeze the clock."""
    routes = {}

    def route(url, params):
        for fragment, handler in routes.get("api", {}).items():
            if fragment in url:
                return handler(url, params) if callable(handler) else handler
        if "/candles" in url:
            return candle_route(url, params)
        if url.endswith("/products/BIP-20DEC30-CDE"):
            return PRODUCT
        return archive_routes({k: v for k, v in routes.items() if k != "api"})(url, params)

    monkeypatch.setattr(data_cli, "make_client", lambda: FakeClient(route))
    monkeypatch.setattr(data_cli, "now", lambda: NOW)
    return routes


def test_tests_cannot_reach_a_shared_data_directory():
    """A swarm worktree exports LAB_DATA_DIR; the autouse fixture must hide it from every test."""
    assert "LAB_DATA_DIR" not in os.environ


def test_defaults_are_real():
    assert isinstance(data_cli.make_client(), HttpClient)
    assert data_cli.now().tzinfo is not None


@pytest.mark.usefixtures("offline")
def test_coinbase_commands(tmp_path, capsys):
    data = tmp_path / "data"
    assert lab(tmp_path, "data", "coinbase-candles", "BTC-USD", "--start", "2026-01-01") == EXIT_OK
    assert "48 rows, 48 new" in capsys.readouterr().out  # 00:00 Jan 1 through 23:00 Jan 2
    args = ("--start", "2026-01-01T00:00:00+00:00", "--end", "2026-01-02")
    assert lab(tmp_path, "data", "coinbase-candles", "BTC-USD", *args) == EXIT_OK
    assert "24 rows, 0 new" in capsys.readouterr().out
    assert lab(tmp_path, "data", "coinbase-perp") == EXIT_OK
    assert set(Store(data).manifest()) == {"coinbase/candles/BTC-USD/3600", "coinbase/perp/BIP-20DEC30-CDE"}


def test_binance_commands(tmp_path, offline, capsys):
    offline["spot/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2024-12.zip"] = make_zip(SPOT_MS)
    offline["futures/um/monthly/klines/BTCUSDT/1h/BTCUSDT-1h-2025-01.zip"] = make_zip(FUTURES)
    offline["futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2025-01.zip"] = make_zip(FUNDING)
    d = ("data", "--data-dir", str(tmp_path / "store"))
    assert lab(tmp_path, *d, "binance-klines", "BTCUSDT", "--from", "2024-12", "--to", "2024-12") == EXIT_OK
    um = ("--market", "um", "--from", "2025-01", "--to", "2025-01")
    assert lab(tmp_path, *d, "binance-klines", "BTCUSDT", *um) == EXIT_OK
    assert lab(tmp_path, *d, "binance-funding", "BTCUSDT", "--from", "2025-01", "--to", "2025-01") == EXIT_OK
    capsys.readouterr()
    assert lab(tmp_path, *d, "status") == EXIT_OK
    manifest = json.loads(capsys.readouterr().out)
    assert sorted(manifest) == [
        "binance/spot/klines/BTCUSDT/1h",
        "binance/um/funding/BTCUSDT",
        "binance/um/klines/BTCUSDT/1h",
    ]


@pytest.mark.usefixtures("offline")
def test_data_dir_from_env(tmp_path, monkeypatch):
    monkeypatch.setenv("LAB_DATA_DIR", str(tmp_path / "env-store"))
    assert lab(tmp_path, "data", "coinbase-perp") == EXIT_OK
    assert (tmp_path / "env-store" / "manifest.json").exists()


@pytest.mark.usefixtures("offline")
def test_bad_timestamp(tmp_path, capsys):
    assert lab(tmp_path, "data", "coinbase-candles", "BTC-USD", "--start", "yesterday-ish") == EXIT_ERROR
    assert "invalid timestamp" in capsys.readouterr().err


GLOBAL = {
    "data": {
        "total_market_cap": {"usd": 2.8e12},
        "total_volume": {"usd": 9.0e10},
        "market_cap_percentage": {"btc": 59.6, "eth": 11.0},
        "updated_at": 1767398400,
    }
}
FRED_BODY = {
    "count": 1,
    "vintage_dates": ["2026-01-01"],
    "observations": [{"date": "2025-12-01", "realtime_start": "2026-01-01", "value": "4.2"}],
}


def test_context_sources(tmp_path, offline, capsys):
    offline["api"] = {
        "stablecoincharts": [{"date": "1767225600", "totalCirculatingUSD": {"peggedUSD": 3.0e11}}],
        "asset-metrics": {
            "data": [
                {
                    "asset": "btc",
                    "time": "2026-01-01T00:00:00Z",
                    "CapMrktCurUSD": "1.7e12",
                    "AdrActCnt": "650000",
                    "CapMVRVCur": "1.9",
                }
            ]
        },
        "/global": GLOBAL,
        "/funding": lambda u, p: {"results": intx_rows(5, 6) if p["result_offset"] == 0 else []},
    }
    for command in (
        "defillama-stablecoins",
        "defillama-usdc",
        "coinmetrics-mcap",
        "coinmetrics-onchain",
        "coingecko-global",
        "coinbase-intx-funding",
    ):
        assert lab(tmp_path, "data", command) == EXIT_OK
    # Incremental refresh starts from the last stored hour: only that boundary row comes back.
    assert lab(tmp_path, "data", "coinbase-intx-funding") == EXIT_OK
    assert lab(tmp_path, "data", "coinbase-intx-funding", "--full") == EXIT_OK
    out = capsys.readouterr().out
    assert "coinmetrics/onchain/btc: fetched 1 rows, 1 new" in out
    assert "coinbase/intx_funding/BTC-PERP: fetched 6 rows, 6 new" in out
    assert "coinbase/intx_funding/BTC-PERP: fetched 1 rows, 0 new" in out
    assert "coinbase/intx_funding/BTC-PERP: fetched 6 rows, 0 new" in out


def test_empty_fetch_writes_nothing(tmp_path, offline, capsys):
    offline["api"] = {"stablecoincharts": []}
    assert lab(tmp_path, "data", "defillama-stablecoins") == EXIT_OK
    assert "fetched 0 rows, 0 new" in capsys.readouterr().out
    assert not Store(tmp_path / "data").manifest()


def test_binance_metrics(tmp_path, offline):
    for day in ("2025-01-01", "2025-01-02"):
        offline[f"futures/um/daily/metrics/BTCUSDT/BTCUSDT-metrics-{day}.zip"] = make_zip(
            METRICS.replace("2025-01-01", day)
        )
    args = ("binance-metrics", "BTCUSDT", "--from", "2025-01-01", "--to", "2025-01-02")
    assert lab(tmp_path, "data", *args) == EXIT_OK
    assert Store(tmp_path / "data").manifest()["binance/um/metrics/BTCUSDT"]["rows"] == 2


def test_fred(tmp_path, offline, monkeypatch, capsys):
    offline["api"] = {"stlouisfed": FRED_BODY}
    assert lab(tmp_path, "data", "fred", "DGS10") == EXIT_ERROR
    assert "needs an API key" in capsys.readouterr().err
    monkeypatch.setenv("FRED_API_KEY", "k3y")
    assert lab(tmp_path, "data", "fred", "DGS10") == EXIT_OK
    assert lab(tmp_path, "data", "fred") == EXIT_OK  # the default series set
    assert len([d for d in Store(tmp_path / "data").manifest() if d.startswith("fred/")]) == 9


def test_record_runs_every_recorder(tmp_path, offline, capsys):
    snapshots = {
        "/book": BOOK,
        "deribit": OPTIONS,
        "liquidation-orders": LIQ,
        "funding-rate-history": OKX_FUNDING,
    }
    offline["api"] = {"/global": GLOBAL, **snapshots}
    assert lab(tmp_path, "data", "record") == EXIT_OK
    assert set(Store(tmp_path / "data").manifest()) == {
        "coinbase/perp/BIP-20DEC30-CDE",
        "coingecko/global",
        "coinbase/book/BTC-USD",
        "coinbase/book/ETH-USD",
        "deribit/options/BTC",
        "deribit/options/ETH",
        "okx/liquidations/BTC-USDT",
        "okx/liquidations/ETH-USDT",
        "okx/funding/BTC-USDT",
        "okx/funding/ETH-USDT",
    }

    offline["api"] = {"/global": {"status": {"error_code": 429}}, **snapshots}
    assert lab(tmp_path, "data", "record") == EXIT_ERROR  # CoinGecko failed...
    assert "cmd_coingecko_global" in capsys.readouterr().err
    # ...but the perp snapshot was still recorded (same frozen clock, so deduplicated to 1 row).
    assert Store(tmp_path / "data").manifest()["coinbase/perp/BIP-20DEC30-CDE"]["rows"] == 1


def test_a_recorder_that_fails_in_an_unexpected_way_does_not_stop_the_later_ones(
    tmp_path, monkeypatch, capsys
):
    ran = []

    def breaks(_root, _args):
        raise KeyError("total_market_cap")

    def works(_root, _args):
        ran.append("later")
        return EXIT_OK

    monkeypatch.setattr(data_cli, "RECORDERS", (breaks, works))
    assert lab(tmp_path, "data", "record") == EXIT_ERROR
    assert ran == ["later"]
    assert "KeyError" in capsys.readouterr().err
