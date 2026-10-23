"""The Binance.US adapter's exact requests and results, which mutation testing showed were under-asserted.

The exchange is a fake transport; every assertion is on what would go over the wire or what the executor is
handed back, so a changed parameter name, sign, rounding direction or boundary cannot pass unnoticed.
"""

import hashlib
import hmac
from urllib.parse import urlencode

import pytest
from test_binance_us import KEY, NOW, RULES, SECRET, Response, adapter, http_error, order, trade

from lab.errors import LabError
from lab.execution import binance_us
from lab.execution.binance_us import ApiError, BinanceUS, Credentials

NOW_MS = int(NOW * 1000)
DAY_MS = 24 * 3600 * 1000


def unsigned(request):
    """Whether a recorded request (method, path, query, headers, url) has no signature or timestamp."""
    return "signature" not in request[2] and "timestamp" not in request[2]


def test_the_credentials_and_the_adapter_hide_the_secret_and_default_to_read_only():
    assert repr(Credentials(KEY, SECRET)) == "Credentials(key=<hidden>, secret=<hidden>)"
    assert BinanceUS(Credentials(KEY, SECRET)).trading is False


def test_times_convert_to_and_from_utc_milliseconds():
    assert binance_us.to_iso(1_760_000_000_000) == "2025-10-09T08:53:20+00:00"
    assert binance_us.to_ms("2025-10-09T08:53:20+00:00") == 1_760_000_000_000


def test_a_signed_call_signs_the_params_then_the_stamp_and_sends_the_timeout():
    seen = {}

    def opener(request, timeout):
        seen.update(timeout=timeout, url=request.full_url, method=request.get_method())
        return Response({})

    broker = BinanceUS(Credentials(KEY, SECRET), opener=opener, clock=lambda: NOW)
    broker.call("POST", "/api/v3/order", {"symbol": "BTCUSDC", "side": "BUY", "skip": None})
    assert seen["timeout"] == 15.0
    assert seen["method"] == "POST"
    body = "symbol=BTCUSDC&side=BUY&timestamp=1760000000000&recvWindow=5000"
    digest = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    assert seen["url"] == f"https://api.binance.us/api/v3/order?{body}&signature={digest}"


def test_transport_errors_name_the_call_and_the_kind_but_nothing_else():
    class Down:  # pylint: disable=too-few-public-methods
        """A transport that always times out."""

        def __call__(self, request, timeout):
            raise TimeoutError("secret detail")

    broker = BinanceUS(Credentials(KEY, SECRET), opener=Down(), clock=lambda: NOW)
    with pytest.raises(LabError) as lost:
        broker.call("GET", "/api/v3/time", signed=False)
    assert str(lost.value) == "binance.us GET /api/v3/time: TimeoutError"
    odd, _ = adapter({("GET", "/api/v3/x"): http_error(418, {"code": -1003, "msg": "Too many requests"})})
    with pytest.raises(ApiError) as caught:
        odd.call("GET", "/api/v3/x")
    assert str(caught.value) == "binance.us /api/v3/x: HTTP 418, code -1003: Too many requests"


def test_an_api_error_without_a_body_has_the_http_code_and_a_bounded_message():
    bare = ApiError("/x", 502, {})
    assert (bare.code, bare.message) == (502, "no message")
    assert str(bare) == "binance.us /x: HTTP 502, code 502: no message"
    long = ApiError("/x", 400, {"code": -1, "msg": "m" * 500})
    assert len(long.message) == 200
    assert long.code == -1


def test_exchange_rules_are_a_public_request_for_the_one_symbol():
    broker, exchange = adapter({("GET", "/api/v3/exchangeInfo"): RULES})
    broker.exchange_rules("ETHUSDC")
    (method, path, query, _headers, _url) = exchange.requests[0]
    assert (method, path, query) == ("GET", "/api/v3/exchangeInfo", {"symbol": "ETHUSDC"})


def test_balances_are_a_signed_account_read_and_missing_cash_is_zero():
    account = {"balances": [{"asset": "BTC", "free": "1", "locked": "0"}]}
    broker, exchange = adapter({("GET", "/api/v3/account"): account})
    held = broker.balances()
    assert held.cash == 0.0
    assert held.qty == {"BTC-USD": 1.0, "ETH-USD": 0.0, "SOL-USD": 0.0}
    (method, path, query, _h, _u) = exchange.requests[0]
    assert (method, path) == ("GET", "/api/v3/account")
    assert "signature" in query


def test_the_clock_skew_is_the_exchanges_time_minus_ours_from_a_public_call():
    broker, exchange = adapter({("GET", "/api/v3/time"): {"serverTime": NOW_MS + 250}})
    assert broker.clock_skew_ms() == 250
    assert exchange.requests[0][:2] == ("GET", "/api/v3/time")
    assert unsigned(exchange.requests[0])
    behind, _ = adapter({("GET", "/api/v3/time"): {"serverTime": NOW_MS - 400}})
    assert behind.clock_skew_ms() == -400


def test_the_account_summary_adds_free_and_locked_and_lists_small_balances_in_order():
    account = {
        "canTrade": True,
        "permissions": ["SPOT", "MARGIN"],
        "balances": [
            {"asset": "USDC", "free": "100", "locked": "20"},
            {"asset": "BTC", "free": "0.5", "locked": "0"},
            {"asset": "ADA", "free": "0", "locked": "0"},
            {"asset": "ETH", "free": "0.25", "locked": "0.25"},
        ],
    }
    broker, exchange = adapter({("GET", "/api/v3/account"): account})
    summary = broker.account_summary()
    assert summary == {
        "can_trade": True,
        "permissions": ["SPOT", "MARGIN"],
        "balances": {"BTC": 0.5, "ETH": 0.5, "USDC": 120.0},
    }
    assert list(summary["balances"]) == ["BTC", "ETH", "USDC"]
    assert exchange.requests[0][:2] == ("GET", "/api/v3/account")
    bare, _ = adapter({("GET", "/api/v3/account"): {"balances": []}})
    assert bare.account_summary() == {"can_trade": False, "permissions": [], "balances": {}}


def test_prices_are_one_public_ticker_call_per_pair():
    broker, exchange = adapter(
        {
            ("GET", "/api/v3/ticker/price"): lambda q: {
                "price": {"BTCUSDC": "7", "ETHUSDC": "3", "SOLUSDC": "5"}[q["symbol"]]
            }
        }
    )
    assert broker.prices() == {"BTC-USD": 7.0, "ETH-USD": 3.0, "SOL-USD": 5.0}
    assert [r[2] for r in exchange.requests] == [
        {"symbol": "BTCUSDC"},
        {"symbol": "ETHUSDC"},
        {"symbol": "SOLUSDC"},
    ]


def test_fills_carry_their_product_side_and_order_id():
    mine = {
        "BTCUSDC": [{**trade(1, NOW_MS - 1000), "orderId": 77}],
        "ETHUSDC": [trade(2, NOW_MS - 500, buyer=False)],
        "SOLUSDC": [trade(3, NOW_MS - 250)],
    }
    broker, exchange = adapter({("GET", "/api/v3/myTrades"): lambda q: mine[q["symbol"]]})
    got = broker.fills(None)
    assert [(f.product, f.side, f.order_id) for f in got] == [
        ("BTC-USD", "buy", "77"),
        ("ETH-USD", "sell", ""),
        ("SOL-USD", "buy", ""),
    ]
    assert [r[0] for r in exchange.requests] == ["GET", "GET", "GET"]


def test_trade_fill_books_the_fee_asset_in_the_logs_terms():
    buy_with_usdc = binance_us.trade_fill("BTC-USD", "BTCUSDC", trade(5, 1_760_000_000_000, fee="0.25"))
    assert (buy_with_usdc.qty, buy_with_usdc.price, buy_with_usdc.fee) == (1.0, 100.0, 0.25)
    assert buy_with_usdc.time == "2025-10-09T08:53:20+00:00"
    assert buy_with_usdc.id == "BTCUSDC-5"


def test_the_windows_cover_the_span_without_gap_or_overlap_in_24_hour_pieces():
    broker, _ = adapter({})
    assert broker.windows("BTCUSDC", None) == [{"symbol": "BTCUSDC", "limit": 1000}]
    start = NOW_MS - 50 * 3600 * 1000
    got = broker.windows("BTCUSDC", binance_us.to_iso(start))
    step = DAY_MS - 1
    assert got == [
        {"symbol": "BTCUSDC", "startTime": start, "endTime": start + step, "limit": 1000},
        {"symbol": "BTCUSDC", "startTime": start + DAY_MS, "endTime": start + DAY_MS + step, "limit": 1000},
        {"symbol": "BTCUSDC", "startTime": start + 2 * DAY_MS, "endTime": NOW_MS, "limit": 1000},
    ]


def test_a_span_that_ends_exactly_on_a_window_edge_does_not_open_an_empty_window():
    broker, _ = adapter({})
    start = NOW_MS - (DAY_MS - 1)  # the first window ends exactly now
    got = broker.windows("BTCUSDC", binance_us.to_iso(start))
    assert got == [{"symbol": "BTCUSDC", "startTime": start, "endTime": NOW_MS, "limit": 1000}]
    now_only = broker.windows("BTCUSDC", binance_us.to_iso(NOW_MS))
    assert now_only == [{"symbol": "BTCUSDC", "startTime": NOW_MS, "endTime": NOW_MS, "limit": 1000}]


def trading(rules=None, answer=None):
    return adapter(
        {
            ("GET", "/api/v3/exchangeInfo"): rules or RULES,
            ("POST", "/api/v3/order"): answer or {"orderId": 9},
        },
        trading=True,
    )


def test_an_order_sends_exactly_these_parameters():
    broker, exchange = trading()
    placed = broker.place(order())
    assert (placed.order_id, placed.accepted, placed.message) == ("9", True, "accepted")
    method, path, query, _h, _u = exchange.requests[-1]
    assert (method, path) == ("POST", "/api/v3/order")
    assert {k: v for k, v in query.items() if k not in ("timestamp", "recvWindow", "signature")} == {
        "symbol": "BTCUSDC",
        "side": "BUY",
        "type": "LIMIT_MAKER",
        "quantity": "0.12345",
        "price": "99.98",
        "newClientOrderId": "2026-10-21-BTC-USD-buy",
        "newOrderRespType": "ACK",
    }
    assert exchange.requests[0][2] == {"symbol": "BTCUSDC"}  # the rules came from exchangeInfo for this pair


def test_a_marketable_order_names_its_time_in_force():
    broker, exchange = trading()
    broker.place(order(side="sell", post_only=False, limit=100.011, product="ETH-USD"))
    query = exchange.requests[-1][2]
    assert (query["symbol"], query["side"], query["type"], query["timeInForce"]) == (
        "ETHUSDC",
        "SELL",
        "LIMIT",
        "GTC",
    )


def test_quantities_and_prices_are_written_without_an_exponent():
    tiny = {
        "symbols": [
            {
                "filters": [
                    {"filterType": "LOT_SIZE", "minQty": "0.00000001", "stepSize": "0.00000001"},
                    {"filterType": "PRICE_FILTER", "tickSize": "0.00000001"},
                ]
            }
        ]
    }
    broker, exchange = trading(tiny)
    broker.place(order(qty=0.00000005, limit=0.0000001))
    query = exchange.requests[-1][2]
    assert (query["quantity"], query["price"]) == ("0.00000005", "0.0000001")


def test_a_quantity_or_notional_exactly_at_the_exchange_minimum_is_accepted():
    broker, exchange = trading()
    assert broker.place(order(qty=0.00001, limit=1_000_000.0)).accepted  # the minimum quantity, 10 dollars
    assert broker.place(order(qty=0.05, limit=100.0)).accepted  # exactly the 5-dollar minimum notional
    assert sum(1 for r in exchange.requests if r[0] == "POST") == 2


def test_a_refusal_for_size_gives_no_order_id_and_the_quantity_and_notional():
    broker, exchange = trading()
    small = broker.place(order(qty=0.01, limit=100.0))
    assert small.order_id == ""
    assert small.accepted is False
    assert small.message == "below the exchange minimum (quantity 0.01, notional 1.00)"
    assert not any(r[0] == "POST" for r in exchange.requests)


def test_an_exchange_refusal_is_a_rejection_with_the_exchanges_words():
    refuse = http_error(400, {"code": -2010, "msg": "Order would immediately match and take."})
    broker, _ = trading(answer=lambda _q: refuse)
    crossing = broker.place(order())
    assert (crossing.order_id, crossing.accepted) == ("", False)
    assert crossing.message == "exchange refused the order: Order would immediately match and take."


def test_the_read_only_adapter_says_how_to_go_live():
    broker, _ = adapter({})
    with pytest.raises(LabError) as caught:
        broker.place(order())
    assert str(caught.value) == "binance.us adapter is read-only: build it with trading=True for a live run"


def test_cancel_all_adds_up_every_pairs_orders_with_one_delete_per_pair():
    def cancels(query):
        return {"BTCUSDC": [{"orderId": 1}, {"orderId": 2}], "ETHUSDC": [{"orderId": 3}]}.get(
            query["symbol"], [{"orderId": 4}]
        )

    broker, exchange = adapter({("DELETE", "/api/v3/openOrders"): cancels}, trading=True)
    assert broker.cancel_all() == 4
    assert [(r[0], r[2]["symbol"]) for r in exchange.requests] == [
        ("DELETE", "BTCUSDC"),
        ("DELETE", "ETHUSDC"),
        ("DELETE", "SOLUSDC"),
    ]
    assert all("signature" in r[2] for r in exchange.requests)


def test_signing_matches_an_independent_computation_with_params():
    broker, exchange = adapter({("GET", "/x"): {}})
    broker.call("GET", "/x", {"a": "1 2"})
    query = exchange.requests[0][2]
    stamped = urlencode({"a": "1 2"}) + f"&timestamp={NOW_MS}&recvWindow=5000"
    assert query["signature"] == hmac.new(SECRET.encode(), stamped.encode(), hashlib.sha256).hexdigest()
