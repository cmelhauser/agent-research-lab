"""The Binance.US adapter on a fake transport: signing, safe errors, rounding, fees, read-only mode."""

import hashlib
import hmac
import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from lab.errors import LabError
from lab.execution import binance_us
from lab.execution.binance_us import ApiError, BinanceUS, Credentials
from lab.execution.broker import OrderRequest

KEY, SECRET = "k-123456", "s-abcdef"
NOW = 1_760_000_000.0


class Response:
    """A urlopen-style response with a body."""

    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Exchange:  # pylint: disable=too-few-public-methods
    """Routes (method, path) to a body, an HTTP error or a callable; remembers every request."""

    def __init__(self, routes):
        self.routes, self.requests = routes, []

    def __call__(self, request, timeout):
        parts = urlsplit(request.full_url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        self.requests.append(
            (request.get_method(), parts.path, query, dict(request.header_items()), request.full_url)
        )
        route = self.routes[(request.get_method(), parts.path)]
        result = route(query) if callable(route) else route
        if isinstance(result, Exception):
            raise result
        return Response(result)


def http_error(code=400, body=None):
    raw = json.dumps(body).encode() if body is not None else b"not json"
    return HTTPError("https://api.binance.us/x", code, "bad", {}, io.BytesIO(raw))


RULES = {
    "symbols": [
        {
            "filters": [
                {"filterType": "LOT_SIZE", "minQty": "0.00001", "stepSize": "0.00001"},
                {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                {"filterType": "NOTIONAL", "minNotional": "5.0"},
            ]
        }
    ]
}


def adapter(routes, *, trading=False):
    exchange = Exchange(routes)
    return BinanceUS(Credentials(KEY, SECRET), trading=trading, opener=exchange, clock=lambda: NOW), exchange


def test_secrets_are_hidden_from_repr_and_the_request_is_signed_like_the_docs_say():
    assert KEY not in repr(Credentials(KEY, SECRET))
    assert SECRET not in repr(Credentials(KEY, SECRET))
    broker, exchange = adapter({("GET", "/api/v3/account"): {"balances": []}})
    assert repr(broker) == "BinanceUS(trading=False)"
    broker.call("GET", "/api/v3/account")
    _, _, query, headers, url = exchange.requests[0]
    assert headers["X-mbx-apikey"] == KEY
    assert SECRET not in url
    assert query["timestamp"] == str(int(NOW * 1000))
    assert query["recvWindow"] == "5000"
    signed = f"timestamp={query['timestamp']}&recvWindow=5000"
    assert query["signature"] == hmac.new(SECRET.encode(), signed.encode(), hashlib.sha256).hexdigest()


def test_a_public_call_carries_no_signature_and_params_are_percent_encoded():
    broker, exchange = adapter({("GET", "/api/v3/ticker/price"): {"price": "1"}})
    broker.call("GET", "/api/v3/ticker/price", {"symbol": "BTC USDC", "skip": None}, signed=False)
    assert "signature" not in exchange.requests[0][4]
    assert "symbol=BTC+USDC" in exchange.requests[0][4]
    assert "skip" not in exchange.requests[0][4]
    bare, plain = adapter({("GET", "/api/v3/time"): {}})
    bare.call("GET", "/api/v3/time", signed=False)
    assert plain.requests[0][4].endswith("/api/v3/time")


def test_errors_carry_the_exchange_message_but_never_the_request():
    broker, _ = adapter({("GET", "/a"): http_error(400, {"code": -1022, "msg": "Signature invalid"})})
    with pytest.raises(ApiError, match="Signature invalid") as caught:
        broker.call("GET", "/a")
    assert caught.value.code == -1022
    assert SECRET not in str(caught.value)
    assert KEY not in str(caught.value)
    for body in (None, ["list"]):
        odd, _ = adapter({("GET", "/a"): http_error(500, body)})
        with pytest.raises(ApiError, match="HTTP 500"):
            odd.call("GET", "/a")
    for failure in (URLError(f"dns {SECRET}"), TimeoutError(), b"<html>"):
        down, _ = adapter({("GET", "/a"): failure})
        with pytest.raises(LabError) as lost:
            down.call("GET", "/a")
        assert SECRET not in str(lost.value)


def test_exchange_rules_are_parsed_once_for_either_notional_filter():
    broker, exchange = adapter({("GET", "/api/v3/exchangeInfo"): RULES})
    rules = broker.exchange_rules("BTCUSDC")
    assert rules == {"step": "0.00001", "min_qty": "0.00001", "tick": "0.01", "min_notional": 5.0}
    broker.exchange_rules("BTCUSDC")
    assert len(exchange.requests) == 1
    old = {
        "symbols": [
            {
                "filters": [
                    *RULES["symbols"][0]["filters"][:2],
                    {"filterType": "MIN_NOTIONAL", "minNotional": "10"},
                ]
            }
        ]
    }
    assert adapter({("GET", "/api/v3/exchangeInfo"): old})[0].exchange_rules("X")["min_notional"] == 10.0
    none = {"symbols": [{"filters": RULES["symbols"][0]["filters"][:2]}]}
    assert adapter({("GET", "/api/v3/exchangeInfo"): none})[0].exchange_rules("X")["min_notional"] == 0.0


def test_balances_count_free_and_locked_usdc_and_coins_and_prices_come_from_the_ticker():
    account = {
        "balances": [
            {"asset": "USDC", "free": "100.5", "locked": "20"},
            {"asset": "BTC", "free": "0.001", "locked": "0.0005"},
            {"asset": "BNB", "free": "9", "locked": "0"},
        ]
    }

    def ticker(query):
        return {"price": "100" if query["symbol"] == "BTCUSDC" else "10"}

    broker, _ = adapter({("GET", "/api/v3/account"): account, ("GET", "/api/v3/ticker/price"): ticker})
    held = broker.balances()
    assert held.cash == pytest.approx(120.5)
    assert held.qty == {"BTC-USD": pytest.approx(0.0015), "ETH-USD": 0.0, "SOL-USD": 0.0}
    assert broker.prices() == {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 10.0}


def trade(id_, time_ms, **changes):  # keys: buyer, qty, price, fee, asset
    got = {"buyer": True, "qty": "1", "price": "100", "fee": "0.1", "asset": "USDC", **changes}
    return {
        "id": id_,
        "qty": got["qty"],
        "price": got["price"],
        "commission": got["fee"],
        "commissionAsset": got["asset"],
        "time": time_ms,
        "isBuyer": got["buyer"],
    }


def test_fills_are_merged_sorted_and_fees_are_turned_into_the_logs_terms():
    mine = {
        "BTCUSDC": [
            trade(2, 1_760_000_100_000, buyer=False),
            trade(1, 1_760_000_000_000, qty="2", fee="0.002", asset="BTC"),
        ],
        "ETHUSDC": [trade(7, 1_760_000_050_000, fee="0.5")],
        "SOLUSDC": [],
    }

    def trades(query):
        return mine[query["symbol"]]

    broker, exchange = adapter({("GET", "/api/v3/myTrades"): trades})
    got = broker.fills("2025-10-09T08:53:20+00:00")
    assert [f.id for f in got] == ["BTCUSDC-1", "ETHUSDC-7", "BTCUSDC-2"]
    first = got[0]
    assert first.qty == pytest.approx(1.998)  # coins received after the fee in coin
    assert first.qty * first.price == pytest.approx(200.0)  # the cash cost is unchanged
    assert first.fee == 0.0
    assert got[1].fee == 0.5
    assert got[2].side == "sell"
    assert exchange.requests[0][2]["startTime"] == str(binance_us.to_ms("2025-10-09T08:53:20+00:00"))
    assert broker.fills(None)
    assert "startTime" not in exchange.requests[-1][2]
    assert binance_us.to_iso(1_760_000_000_000).startswith("2025-10-09")


@pytest.mark.parametrize(
    "bad",
    [trade(1, 1, asset="BNB"), trade(2, 1, buyer=False, fee="0.001", asset="BTC")],
    ids=["bnb-fee", "coin-fee-on-a-sell"],
)
def test_an_unsupported_fee_asset_is_refused(bad):
    broker, _ = adapter({("GET", "/api/v3/myTrades"): [bad]})
    with pytest.raises(LabError, match="fee paid in"):
        broker.fills(None)


def order(**changes):
    return OrderRequest(
        **{
            "product": "BTC-USD",
            "side": "buy",
            "qty": 0.123456789,
            "limit": 99.987,
            "client_id": "2026-10-21-BTC-USD-buy",
            "post_only": True,
            **changes,
        }
    )


def test_orders_are_rounded_to_the_exchange_rules_and_sent_post_only_or_marketable():
    def sent(_query):
        return {"orderId": 4242}

    broker, exchange = adapter(
        {("GET", "/api/v3/exchangeInfo"): RULES, ("POST", "/api/v3/order"): sent}, trading=True
    )
    placed = broker.place(order())
    assert placed.accepted
    assert placed.order_id == "4242"
    query = exchange.requests[-1][2]
    assert query["type"] == "LIMIT_MAKER"
    assert "timeInForce" not in query
    assert query["quantity"] == "0.12345"  # down to the step
    assert query["price"] == "99.98"  # a buy rounds down
    assert query["side"] == "BUY"
    assert query["newClientOrderId"] == "2026-10-21-BTC-USD-buy"
    broker.place(order(side="sell", post_only=False, limit=100.011))
    query = exchange.requests[-1][2]
    assert query["type"] == "LIMIT"
    assert query["timeInForce"] == "GTC"
    assert query["price"] == "100.02"  # a sell rounds up


def test_orders_below_the_minimum_and_exchange_refusals_come_back_as_rejections():
    def refuse(_query):
        return http_error(400, {"code": -2010, "msg": "Order would immediately match and take."})

    broker, exchange = adapter(
        {("GET", "/api/v3/exchangeInfo"): RULES, ("POST", "/api/v3/order"): refuse}, trading=True
    )
    tiny = broker.place(order(qty=0.01))  # 0.01 * 100 = 1 dollar, under the 5 dollar minimum
    assert not tiny.accepted
    assert "minimum" in tiny.message
    assert not any(r[0] == "POST" for r in exchange.requests)
    dust = broker.place(order(qty=0.000001))
    assert not dust.accepted
    crossing = broker.place(order())
    assert not crossing.accepted
    assert "immediately match" in crossing.message


def test_the_adapter_will_not_place_while_read_only():
    broker, exchange = adapter({})
    with pytest.raises(LabError, match="read-only"):
        broker.place(order())
    assert broker.cancel_all() == 0
    assert not exchange.requests


def test_cancel_all_counts_cancelled_orders_and_ignores_nothing_open_but_nothing_else():
    def cancels(query):
        if query["symbol"] == "BTCUSDC":
            return [{"orderId": 1}, {"orderId": 2}]
        return http_error(400, {"code": -2011, "msg": "Unknown order"})

    broker, _ = adapter({("DELETE", "/api/v3/openOrders"): cancels}, trading=True)
    assert broker.cancel_all() == 2
    broken, _ = adapter(
        {("DELETE", "/api/v3/openOrders"): http_error(401, {"code": -2015, "msg": "Invalid API-key"})},
        trading=True,
    )
    with pytest.raises(ApiError, match="Invalid API-key"):
        broken.cancel_all()


def test_a_span_longer_than_a_day_is_read_in_24_hour_windows_and_overlap_is_harmless():
    calls = []

    def trades(query):
        calls.append((query["symbol"], query.get("startTime"), query.get("endTime")))
        return [{**trade(7, 1_759_900_000_000), "orderId": 99}]  # the same trade shows up in every window

    broker, _ = adapter({("GET", "/api/v3/myTrades"): trades})
    got = broker.fills(binance_us.to_iso(int(NOW * 1000) - 50 * 3600 * 1000))  # 50 hours before "now"
    btc = [c for c in calls if c[0] == "BTCUSDC"]
    assert len(btc) == 3
    for start, end in ((b[1], b[2]) for b in btc):
        assert int(end) - int(start) < 24 * 3600 * 1000  # the exchange's limit on a start-and-end query
    assert [int(b[1]) for b in btc] == sorted(int(b[1]) for b in btc)
    assert len({f.id for f in got}) == 3  # one id per symbol, however many windows returned it
    assert got[0].order_id == "99"
    (_, start, end) = calls[0]
    assert start is not None
    assert end is not None
    again = adapter({("GET", "/api/v3/myTrades"): trades})[0].fills(None)
    assert again
    assert calls[-1][1] is None
