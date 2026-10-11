"""`lab data` commands end to end, offline."""

import json
from datetime import UTC, datetime

import pytest
from conftest import lab
from fakes import FakeClient, archive_routes, make_zip
from test_data_binance import FUNDING, FUTURES, SPOT_MS
from test_data_coinbase import PRODUCT, candle_route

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
        if "/candles" in url:
            return candle_route(url, params)
        if url.endswith("/products/BIP-20DEC30-CDE"):
            return PRODUCT
        return archive_routes(routes)(url, params)

    monkeypatch.setattr(data_cli, "make_client", lambda: FakeClient(route))
    monkeypatch.setattr(data_cli, "now", lambda: NOW)
    return routes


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
