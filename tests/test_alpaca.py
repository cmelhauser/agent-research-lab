"""The Alpaca paper adapter on a fake transport and `lab paper ping-alpaca`: requests, errors, read-only."""

import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest
from conftest import lab
from test_binance_us import Response

from lab.errors import LabError
from lab.execution import alpaca
from lab.execution.alpaca import Alpaca, AlpacaError
from lab.execution.binance_us import Credentials
from lab.paper import cli

KEY, SECRET = "pk-123456", "ps-abcdef"
ACCOUNT = {
    "account_number": "PA0TEST1234",
    "status": "ACTIVE",
    "equity": "250.5",
    "cash": "250.5",
    "buying_power": "501",
    "trading_blocked": False,
    "account_blocked": False,
}
CLOCK = {"is_open": False, "next_open": "2026-10-23T13:30:00Z", "next_close": "2026-10-23T20:00:00Z"}
QUOTES = {
    "quotes": {
        "BIL": {"bp": 91.4, "ap": 91.5},
        "DBMF": {"bp": 0.0, "ap": 0.0},
        "SPY": {"bp": 599.9, "ap": 600.1},
    }
}


class Paper:  # pylint: disable=too-few-public-methods
    """Routes (method, host, path) to a body, an error or a callable; remembers every request."""

    def __init__(self, routes):
        self.routes, self.requests = routes, []

    def __call__(self, request, timeout):
        parts = urlsplit(request.full_url)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        sent = json.loads(request.data) if request.data else None
        self.requests.append(
            {
                "method": request.get_method(),
                "host": parts.netloc,
                "path": parts.path,
                "url": request.full_url,
                "query": query,
                "headers": dict(request.header_items()),
                "body": sent,
                "timeout": timeout,
            }
        )
        result = self.routes[(request.get_method(), parts.path)]
        result = result(sent) if callable(result) else result
        if isinstance(result, Exception):
            raise result
        return Response(result)


def http_error(code, body):
    raw = json.dumps(body).encode() if body is not None else b"not json"
    return HTTPError("https://paper-api.alpaca.markets/x", code, "bad", {}, io.BytesIO(raw))


def adapter(routes, *, trading=False):
    exchange = Paper(routes)
    return Alpaca(Credentials(KEY, SECRET), trading=trading, opener=exchange), exchange


def test_a_request_carries_the_keys_in_headers_only_and_goes_to_the_paper_host():
    broker, exchange = adapter({("GET", "/v2/account"): ACCOUNT})
    broker.account_summary()
    sent = exchange.requests[0]
    assert sent["host"] == "paper-api.alpaca.markets"
    assert sent["headers"]["Apca-api-key-id"] == KEY
    assert sent["headers"]["Apca-api-secret-key"] == SECRET
    assert sent["timeout"] == 15.0
    assert sent["query"] == {}
    assert repr(broker) == "Alpaca(paper, trading=False)"
    assert KEY not in repr(broker)
    assert alpaca.TRADING_BASE == "https://paper-api.alpaca.markets"


def test_the_account_summary_reads_the_fields_and_flags_a_block():
    broker, _ = adapter({("GET", "/v2/account"): ACCOUNT})
    assert broker.account_summary() == {
        "number": "PA0TEST1234",
        "status": "ACTIVE",
        "equity": 250.5,
        "cash": 250.5,
        "buying_power": 501.0,
        "blocked": False,
    }
    for flag in ("trading_blocked", "account_blocked"):
        blocked, _ = adapter({("GET", "/v2/account"): {**ACCOUNT, flag: True}})
        assert blocked.account_summary()["blocked"] is True
    bare = {k: v for k, v in ACCOUNT.items() if k not in ("status", "trading_blocked", "account_blocked")}
    odd, _ = adapter({("GET", "/v2/account"): bare})
    assert odd.account_summary()["status"] == "unknown"
    assert odd.account_summary()["blocked"] is False


def test_the_clock_and_positions_are_parsed():
    broker, exchange = adapter(
        {
            ("GET", "/v2/clock"): {**CLOCK, "timestamp": "x"},
            ("GET", "/v2/positions"): [
                {"symbol": "SPY", "qty": "0.1", "market_value": "60.01"},
                {"symbol": "BIL", "qty": "1.5", "market_value": "137.2"},
            ],
        }
    )
    assert broker.clock() == {
        "is_open": False,
        "next_open": CLOCK["next_open"],
        "next_close": CLOCK["next_close"],
    }
    assert broker.positions() == {
        "SPY": {"qty": 0.1, "market_value": 60.01},
        "BIL": {"qty": 1.5, "market_value": 137.2},
    }
    assert [r["path"] for r in exchange.requests] == ["/v2/clock", "/v2/positions"]


def test_quotes_come_from_the_data_host_on_the_free_feed_and_a_missing_quote_is_zero():
    broker, exchange = adapter({("GET", "/v2/stocks/quotes/latest"): QUOTES})
    got = broker.quotes(("BIL", "DBMF", "PDBC", "SPY"))
    assert got == {"BIL": (91.4, 91.5), "DBMF": (0.0, 0.0), "PDBC": (0.0, 0.0), "SPY": (599.9, 600.1)}
    sent = exchange.requests[0]
    assert sent["host"] == "data.alpaca.markets"
    assert sent["query"] == {"symbols": "BIL,DBMF,PDBC,SPY", "feed": "iex"}


def test_errors_carry_alpacas_message_but_never_the_keys():
    broker, _ = adapter({("GET", "/v2/account"): http_error(403, {"message": "forbidden."})})
    with pytest.raises(AlpacaError) as caught:
        broker.account_summary()
    assert str(caught.value) == "alpaca /v2/account: HTTP 403: forbidden."
    assert caught.value.status == 403
    for text in (KEY, SECRET):
        assert text not in str(caught.value)
    odd, _ = adapter({("GET", "/v2/account"): http_error(500, None)})
    with pytest.raises(AlpacaError, match="HTTP 500: no message"):
        odd.account_summary()
    for failure in (URLError(f"dns {SECRET}"), TimeoutError(), b"<html>"):
        down, _ = adapter({("GET", "/v2/account"): failure})
        with pytest.raises(LabError) as lost:
            down.account_summary()
        assert SECRET not in str(lost.value)
    assert str(lost.value) == "alpaca GET /v2/account: JSONDecodeError"


def test_a_read_only_adapter_refuses_to_place_an_order():
    broker, exchange = adapter({})
    with pytest.raises(LabError) as caught:
        broker.place_order("SPY", "buy", 10.0, "c1")
    assert str(caught.value) == "alpaca adapter is read-only: build it with trading=True for paper orders"
    assert not exchange.requests


def test_a_paper_order_is_a_fractional_day_market_order_by_dollar_amount():
    broker, exchange = adapter({("POST", "/v2/orders"): {"id": "ord-1", "status": "accepted"}}, trading=True)
    placed = broker.place_order("SPY", "buy", 12.345, "2026-10-23-SPY-buy")
    assert (placed.order_id, placed.accepted, placed.message) == ("ord-1", True, "accepted")
    sent = exchange.requests[0]
    assert sent["method"] == "POST"
    assert sent["body"] == {
        "symbol": "SPY",
        "side": "buy",
        "type": "market",
        "time_in_force": "day",
        "notional": "12.35",
        "client_order_id": "2026-10-23-SPY-buy",
    }
    assert sent["headers"]["Content-type"] == "application/json"
    refused, _ = adapter(
        {("POST", "/v2/orders"): http_error(422, {"message": "insufficient buying power"})}, trading=True
    )
    rejected = refused.place_order("SPY", "buy", 12.0, "c2")
    assert (rejected.order_id, rejected.accepted) == ("", False)
    assert rejected.message == "alpaca refused the order: insufficient buying power"
    quiet, _ = adapter({("POST", "/v2/orders"): {"id": "ord-2"}}, trading=True)
    assert quiet.place_order("SPY", "sell", 5.0, "c3").message == "accepted"


def fake_alpaca(monkeypatch, seen_keys=None):
    routes = {
        ("GET", "/v2/account"): ACCOUNT,
        ("GET", "/v2/clock"): CLOCK,
        ("GET", "/v2/positions"): [{"symbol": "SPY", "qty": "0.1", "market_value": "60"}],
        ("GET", "/v2/stocks/quotes/latest"): QUOTES,
    }

    def factory(creds, trading=False):
        if seen_keys is not None:
            seen_keys.update(key=creds.key, secret=creds.secret)
        return Alpaca(creds, trading=trading, opener=Paper(routes))

    monkeypatch.setattr(cli, "Alpaca", factory)


def test_ping_alpaca_reports_the_connection_without_a_secret(tmp_path, monkeypatch, capsys):
    (tmp_path / ".env").write_text(f"ALPACA_API_KEY={KEY}\nALPACA_API_SECRET={SECRET}\n", encoding="utf-8")
    seen = {}
    fake_alpaca(monkeypatch, seen)
    assert lab(tmp_path, "paper", "ping-alpaca", "--env-file", ".env") == 0
    out = capsys.readouterr().out
    assert seen == {"key": KEY, "secret": SECRET}
    assert (
        "paper account ACTIVE: equity 250.50, cash 250.50, buying power 501.00; trading blocked: False" in out
    )
    assert "market open: False; next open 2026-10-23T13:30:00Z, next close 2026-10-23T20:00:00Z" in out
    assert "positions: SPY 0.1" in out
    assert "BIL: bid 91.40, ask 91.50, spread 10.9 bps" in out
    assert "DBMF: bid 0.00, ask 0.00, spread no quote" in out
    assert "read connection OK: no order was placed" in out
    assert KEY not in out
    assert SECRET not in out


def test_ping_alpaca_takes_the_environment_or_names_what_is_missing(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(alpaca.KEY_ENV, raising=False)
    monkeypatch.delenv(alpaca.SECRET_ENV, raising=False)
    assert lab(tmp_path, "paper", "ping-alpaca") == 2
    assert "ALPACA_API_KEY and ALPACA_API_SECRET" in capsys.readouterr().err
    (tmp_path / ".env").write_text("OTHER=1\n", encoding="utf-8")
    assert lab(tmp_path, "paper", "ping-alpaca", "--env-file", ".env") == 2
    assert "OTHER" in capsys.readouterr().err
    monkeypatch.setenv(alpaca.KEY_ENV, "env-key")
    monkeypatch.setenv(alpaca.SECRET_ENV, "env-secret")
    seen = {}
    fake_alpaca(monkeypatch, seen)
    assert lab(tmp_path, "paper", "ping-alpaca") == 0
    assert seen == {"key": "env-key", "secret": "env-secret"}


def test_a_read_only_default_and_a_long_message_is_cut_to_two_hundred_characters():
    assert Alpaca(Credentials(KEY, SECRET)).trading is False
    assert len(AlpacaError("/v2/x", 400, {"message": "m" * 500}).message) == 200


def test_the_request_asks_for_json_and_has_no_stray_question_mark():
    broker, exchange = adapter({("GET", "/v2/clock"): {**CLOCK, "is_open": True}})
    assert broker.clock()["is_open"] is True
    sent = exchange.requests[0]
    assert sent["url"] == "https://paper-api.alpaca.markets/v2/clock"
    assert sent["headers"]["Accept"] == "application/json"


def test_the_order_status_is_the_message_when_alpaca_gives_one():
    broker, _ = adapter({("POST", "/v2/orders"): {"id": "o1", "status": "pending_new"}}, trading=True)
    assert broker.place_order("SPY", "buy", 10.0, "c1").message == "pending_new"


def test_ping_alpaca_refuses_a_key_from_another_paper_account(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(alpaca.KEY_ENV, "env-key")
    monkeypatch.setenv(alpaca.SECRET_ENV, "env-secret")
    fake_alpaca(monkeypatch)
    assert lab(tmp_path, "paper", "ping-alpaca", "--expect-account", "PA0OTHER9999") == 2
    err = capsys.readouterr().err
    assert "ending 1234, not the one you expect (ending 9999)" in err
    assert "PA0TEST1234" not in err
    assert lab(tmp_path, "paper", "ping-alpaca", "--expect-account", "PA0TEST1234") == 0
    assert "paper account ACTIVE" in capsys.readouterr().out


def test_a_raw_order_is_refused_while_read_only_and_a_refusal_comes_back_as_a_rejection():
    quiet, exchange = adapter({})
    with pytest.raises(LabError, match="read-only"):
        quiet.submit({"symbol": "BTC/USD"})
    assert not exchange.requests
    refused, _ = adapter(
        {("POST", "/v2/orders"): http_error(403, {"message": "insufficient balance"})}, trading=True
    )
    placed = refused.submit({"symbol": "BTC/USD"})
    assert (placed.order_id, placed.accepted) == ("", False)
    assert placed.message == "alpaca refused the order: insufficient balance"


def test_a_crypto_order_is_good_till_cancelled_because_alpaca_refuses_day_orders_for_pairs():
    broker, exchange = adapter({("POST", "/v2/orders"): {"id": "ord-3", "status": "accepted"}}, trading=True)
    broker.place_order("BTC/USD", "buy", 5.0, "c4")
    assert exchange.requests[0]["body"]["time_in_force"] == "gtc"
    assert exchange.requests[0]["body"]["symbol"] == "BTC/USD"


def test_a_raw_order_is_posted_as_it_is_and_the_placement_carries_alpacas_id_and_status():
    order = {"symbol": "BTC/USD", "side": "buy", "type": "market", "notional": "5.00", "time_in_force": "gtc"}
    broker, exchange = adapter({("POST", "/v2/orders"): {"id": "o-9", "status": "new"}}, trading=True)
    placed = broker.submit(order)
    assert (placed.order_id, placed.accepted, placed.message) == ("o-9", True, "new")
    sent = exchange.requests[0]
    assert (sent["method"], sent["path"], sent["body"]) == ("POST", "/v2/orders", order)
    quiet, _ = adapter({("POST", "/v2/orders"): {"id": "o-10"}}, trading=True)
    assert quiet.submit(order).message == "accepted"  # no status in the reply: accepted
    read_only, _ = adapter({})
    with pytest.raises(LabError) as caught:
        read_only.submit(order)
    assert str(caught.value) == "alpaca adapter is read-only: build it with trading=True for paper orders"


def test_the_account_summary_has_an_empty_number_when_alpaca_omits_it():
    body = {"status": "ACTIVE", "equity": "1", "cash": "1", "buying_power": "2"}
    broker, _ = adapter({("GET", "/v2/account"): body})
    assert broker.account_summary()["number"] == ""
