"""The Alpaca crypto paper account as the pilot's exchange: balances, prices, fills, fees, orders, CLI."""

import pytest
from conftest import lab
from test_alpaca import ACCOUNT, Paper
from test_execution_cli import world
from test_paper_pilot import GUARD, deposit

from lab.execution import alpaca, alpaca_crypto
from lab.execution.alpaca import Alpaca
from lab.execution.alpaca_crypto import AlpacaCrypto
from lab.execution.binance_us import Credentials
from lab.execution.broker import OrderRequest
from lab.paper import cli, pilot, runner

ORDER = {
    "id": "o-1",
    "symbol": "BTC/USD",
    "side": "buy",
    "filled_qty": "0.002",
    "filled_avg_price": "80000",
    "filled_at": "2026-10-26T14:00:05Z",
    "submitted_at": "2026-10-26T14:00:00Z",
}
QUOTES = {"quotes": {"BTC/USD": {"bp": 79990.0, "ap": 80010.0}, "ETH/USD": {"bp": 0.0, "ap": 2400.0}}}
ROUTES = {
    ("GET", "/v2/account"): {**ACCOUNT, "cash": "150.5"},
    ("GET", "/v2/positions"): [{"symbol": "BTCUSD", "qty": "0.002", "market_value": "160"}],
    ("GET", "/v1beta3/crypto/us/latest/quotes"): QUOTES,
    ("GET", "/v2/orders"): [ORDER],
    ("POST", "/v2/orders"): {"id": "o-9", "status": "accepted"},
    ("DELETE", "/v2/orders"): [{"id": "a"}, {"id": "b"}],
    ("GET", "/v2/clock"): {"is_open": True, "next_open": "x", "next_close": "y"},
    ("GET", "/v2/stocks/quotes/latest"): {"quotes": {}},
}


def crypto(routes=None, trading=True):
    exchange = Paper(routes or ROUTES)
    return AlpacaCrypto(Alpaca(Credentials("k", "s"), trading=trading, opener=exchange)), exchange


def test_balances_are_cash_and_each_coin_with_the_slash_dropped_by_alpaca_restored():
    got = crypto()[0].balances()
    assert got.cash == 150.5
    assert got.qty == {"BTC-USD": 0.002, "ETH-USD": 0.0, "SOL-USD": 0.0}


def test_prices_are_the_mid_and_a_one_sided_quote_uses_the_side_that_exists():
    broker, exchange = crypto()
    got = broker.prices()
    assert got["BTC-USD"] == 80000.0
    assert got["ETH-USD"] == 2400.0
    assert got["SOL-USD"] == 0.0
    sent = exchange.requests[0]
    assert sent["host"] == "data.alpaca.markets"
    assert sent["query"] == {"symbols": "BTC/USD,ETH/USD,SOL/USD"}


def test_a_filled_buy_is_booked_at_the_coins_received_after_the_fee_and_costs_the_same_cash():
    fill = crypto()[0].fills("2026-10-26T00:00:00+00:00")[0]
    assert fill.product == "BTC-USD"
    assert fill.qty == pytest.approx(0.002 * (1 - alpaca_crypto.FEE_RATE))
    assert fill.qty * fill.price == pytest.approx(0.002 * 80000.0)
    assert fill.fee == 0.0
    assert (fill.id, fill.order_id, fill.time) == ("o-1", "o-1", "2026-10-26T14:00:05Z")


def test_a_filled_sell_carries_a_dollar_fee_and_unfilled_or_foreign_orders_are_left_out():
    sell = {**ORDER, "id": "o-2", "side": "sell"}
    unfilled = {**ORDER, "id": "o-3", "filled_qty": "0"}
    stock = {**ORDER, "id": "o-4", "symbol": "SPY"}
    cancelled = {**ORDER, "id": "o-5", "filled_qty": None}
    broker, exchange = crypto({**ROUTES, ("GET", "/v2/orders"): [sell, unfilled, stock, cancelled]})
    fills = broker.fills(None)
    assert [f.id for f in fills] == ["o-2"]
    assert fills[0].fee == pytest.approx(alpaca_crypto.FEE_RATE * 0.002 * 80000.0)
    assert fills[0].qty == 0.002
    assert exchange.requests[-1]["query"] == {"status": "closed", "limit": "500", "direction": "asc"}
    broker.fills("2026-10-26T00:00:00+00:00")
    assert exchange.requests[-1]["query"]["after"] == "2026-10-26T00:00:00+00:00"


def test_a_filled_order_without_a_fill_time_uses_its_submission_time():
    bare = {k: v for k, v in ORDER.items() if k != "filled_at"}
    fill = crypto({**ROUTES, ("GET", "/v2/orders"): [bare]})[0].fills(None)[0]
    assert fill.time == "2026-10-26T14:00:00Z"


def test_an_order_is_a_gtc_limit_in_coin_with_the_clients_id():
    broker, exchange = crypto()
    placed = broker.place(OrderRequest("SOL-USD", "buy", 0.1717, 103.505, "2026-10-26-SOL-USD-buy", True))
    assert (placed.order_id, placed.accepted) == ("o-9", True)
    body = exchange.requests[-1]["body"]
    assert body == {
        "symbol": "SOL/USD",
        "side": "buy",
        "type": "limit",
        "time_in_force": "gtc",
        "qty": "0.1717",
        "limit_price": "103.505",
        "client_order_id": "2026-10-26-SOL-USD-buy",
    }


def test_numbers_are_plain_decimals_without_a_trailing_tail():
    assert alpaca_crypto.number(0.00104815) == "0.00104815"
    assert alpaca_crypto.number(81601.29) == "81601.29"
    assert alpaca_crypto.number(2.0) == "2"
    assert alpaca_crypto.number(1e-9) == "0.000000001"


def test_cancel_all_counts_what_was_cancelled_and_does_nothing_when_read_only():
    broker, _ = crypto()
    assert broker.cancel_all() == 2
    quiet, exchange = crypto(trading=False)
    assert quiet.cancel_all() == 0
    assert not exchange.requests
    assert "AlpacaCrypto(" in repr(quiet)


def seed_env(tmp_path, monkeypatch, account="PA0TEST1234"):
    for name in (alpaca.CRYPTO_KEY_ENV, alpaca.CRYPTO_SECRET_ENV, alpaca.CRYPTO_ACCOUNT_ENV):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text(
        f"ALPACA_CRYPTO_API_KEY=ck\nALPACA_CRYPTO_API_SECRET=cs\nALPACA_CRYPTO_ACCOUNT_NUMBER={account}\n"
        "ALPACA_API_KEY=sk\nALPACA_API_SECRET=ss\n",
        encoding="utf-8",
    )


def patch_alpaca(monkeypatch, routes=None, seen=None):
    exchange = Paper(routes or ROUTES)

    def factory(creds, trading=False):
        if seen is not None:
            seen.append((creds.key, trading))
        return Alpaca(creds, trading=trading, opener=exchange)

    monkeypatch.setattr(cli, "Alpaca", factory)
    return exchange


def test_the_crypto_account_uses_its_own_variable_names_and_is_checked_against_its_own_number(
    tmp_path, monkeypatch, capsys
):
    seed_env(tmp_path, monkeypatch)
    seen = []
    patch_alpaca(monkeypatch, seen=seen)
    assert lab(tmp_path, "paper", "ping-alpaca", "--account", "crypto", "--env-file", ".env") == 0
    out = capsys.readouterr().out
    assert seen == [("ck", False)]
    assert "BTC/USD: bid 79,990.00, ask 80,010.00" in out
    seed_env(tmp_path, monkeypatch, account="PA0OTHER9999")
    assert lab(tmp_path, "paper", "ping-alpaca", "--account", "crypto", "--env-file", ".env") == 2
    assert "ending 1234, not the one you expect" in capsys.readouterr().err


def test_the_stock_account_keeps_its_own_names_and_etf_orders_refuse_the_crypto_account(
    tmp_path, monkeypatch, capsys
):
    seed_env(tmp_path, monkeypatch)
    seen = []
    patch_alpaca(monkeypatch, seen=seen)
    assert lab(tmp_path, "paper", "ping-alpaca", "--env-file", ".env") == 0
    assert seen == [("sk", False)]
    capsys.readouterr()
    assert lab(tmp_path, "paper", "etf-orders", "--account", "crypto", "--env-file", ".env") == 2
    assert "stock account" in capsys.readouterr().err


def test_sync_through_the_crypto_venue_records_the_fills_in_the_pilot_log(tmp_path, monkeypatch, capsys):
    seed_env(tmp_path, monkeypatch)
    runner.append(
        runner.folder(tmp_path, pilot.RULE), "fills.jsonl", deposit(250.0, "2026-10-25T00:00:00+00:00")
    )
    patch_alpaca(monkeypatch)
    assert lab(tmp_path, "paper", "sync", "--venue", "alpaca-crypto", "--env-file", ".env") in (0, 1)
    out = capsys.readouterr().out
    assert "synced 1 new fill" in out
    assert pilot.events_of(tmp_path)[-1]["source"] == "exchange"


def test_execute_through_the_crypto_venue_is_a_dry_run_unless_both_switches_are_set(
    tmp_path, monkeypatch, capsys
):
    seed_env(tmp_path, monkeypatch)
    exchange = patch_alpaca(monkeypatch, {**ROUTES, ("GET", "/v2/orders"): [], ("GET", "/v2/positions"): []})
    world(tmp_path, monkeypatch, None)
    monkeypatch.setattr(cli, "build_broker", lambda trading: pytest.fail("the Binance adapter was built"))
    monkeypatch.delenv(cli.LIVE_ENV, raising=False)
    args = (
        "paper",
        "--data-dir",
        str(tmp_path / "data"),
        "execute",
        "--venue",
        "alpaca-crypto",
        "--env-file",
        ".env",
        "--guard",
        str(GUARD),
    )
    assert lab(tmp_path, *args) in (0, 1)
    assert "dry run" in capsys.readouterr().out
    assert not any(r["method"] == "POST" for r in exchange.requests)


def test_a_live_run_through_the_crypto_venue_places_limit_orders_on_the_paper_account(
    tmp_path, monkeypatch, capsys
):
    seed_env(tmp_path, monkeypatch)
    quotes = {
        "quotes": {
            "BTC/USD": {"bp": 99.99, "ap": 100.01},
            "ETH/USD": {"bp": 9.999, "ap": 10.001},
            "SOL/USD": {"bp": 49.99, "ap": 50.01},
        }
    }
    routes = {
        **ROUTES,
        ("GET", "/v2/account"): {**ACCOUNT, "cash": "250.0"},
        ("GET", "/v2/positions"): [],
        ("GET", "/v2/orders"): [],
        ("GET", "/v1beta3/crypto/us/latest/quotes"): quotes,
    }
    exchange = patch_alpaca(monkeypatch, routes)
    world(tmp_path, monkeypatch, None)
    monkeypatch.setenv(cli.LIVE_ENV, "1")
    args = ("paper", "--data-dir", str(tmp_path / "data"), "execute", "--live", "--venue", "alpaca-crypto")
    code = lab(tmp_path, *args, "--env-file", ".env", "--guard", str(GUARD))
    assert code == 0
    assert "LIVE" in capsys.readouterr().out
    posts = [r["body"] for r in exchange.requests if r["method"] == "POST"]
    assert {p["symbol"] for p in posts} >= {"BTC/USD", "ETH/USD"}
    assert all(p["type"] == "limit" and p["time_in_force"] == "gtc" for p in posts)
    assert posts[0]["client_order_id"].startswith("2026-10-21-")
