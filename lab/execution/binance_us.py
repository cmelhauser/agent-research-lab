"""The Binance.US spot adapter for the executor (`lab.execution.broker.Broker`).

Products are the pilot's names (`BTC-USD`, `ETH-USD`) mapped to USDC pairs (`BTCUSDC`, `ETHUSDC`); USDC is the
account's cash, counted 1:1 with dollars. The key and secret come from the deployment (the owner's secret
store, injected as environment variables) and live only in this object: they are never printed, logged or put
in an error message, and `repr` hides them. The adapter starts **read-only**: `place` refuses unless it was
built with `trading=True`, which the caller does only for an explicit live run. Reads need no trade right.

Signing follows Binance.US's documentation: the query string (percent-encoded) with a `timestamp` and a
`recvWindow` is signed with HMAC SHA-256 using the secret, the signature is appended as `signature`, and the
key goes in the `X-MBX-APIKEY` header. Requests are never retried here: the executor's client order ids make
a repeat harmless, and a blind retry of an order is not.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, NamedTuple
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lab.errors import LabError
from lab.execution.broker import Balances, BrokerFill, OrderRequest, Placement

BASE = "https://api.binance.us"
CASH = "USDC"
SYMBOLS = {"BTC-USD": "BTCUSDC", "ETH-USD": "ETHUSDC", "SOL-USD": "SOLUSDC"}
RECV_WINDOW_MS = 5000
TIMEOUT_S = 15.0


class Credentials(NamedTuple):
    """An API key and secret. Hidden from `repr` so a stray print or log line cannot leak them."""

    key: str
    secret: str

    def __repr__(self) -> str:
        """A representation that hides the key and the secret."""
        return "Credentials(key=<hidden>, secret=<hidden>)"


def to_iso(ms: int) -> str:
    """A Binance millisecond timestamp as an ISO UTC string."""
    return datetime.fromtimestamp(ms / 1000.0, tz=UTC).isoformat()


def to_ms(iso: str) -> int:
    """An ISO time as Binance milliseconds."""
    return int(datetime.fromisoformat(iso).timestamp() * 1000)


def quantize(value: float, step: str, rounding: str) -> Decimal:
    """`value` rounded to a multiple of `step` (as Binance's string), down or up."""
    unit = Decimal(step)
    return (Decimal(str(value)) / unit).to_integral_value(rounding=rounding) * unit


class BinanceUS:
    """Balances, prices, fills, orders and cancels on Binance.US spot, for the executor."""

    def __init__(
        self,
        credentials: Credentials,
        *,
        trading: bool = False,
        opener: Callable = urlopen,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """An adapter with the given credentials; read-only unless `trading`."""
        self.credentials, self.trading, self.opener, self.clock = credentials, trading, opener, clock
        self.rules: dict[str, dict] = {}

    def __repr__(self) -> str:
        """A description that shows the mode and hides the credentials."""
        return f"BinanceUS(trading={self.trading})"

    def call(
        self, method: str, path: str, params: dict[str, Any] | None = None, *, signed: bool = True
    ) -> Any:
        """One request; the JSON body, or a `LabError` that never contains the key, secret or signature."""
        query = urlencode({k: v for k, v in (params or {}).items() if v is not None})
        headers = {"X-MBX-APIKEY": self.credentials.key}
        if signed:
            stamped = urlencode({"timestamp": int(self.clock() * 1000), "recvWindow": RECV_WINDOW_MS})
            query = f"{query}&{stamped}" if query else stamped
            digest = hmac.new(self.credentials.secret.encode(), query.encode(), hashlib.sha256).hexdigest()
            query = f"{query}&signature={digest}"
        request = Request(
            f"{BASE}{path}?{query}" if query else f"{BASE}{path}", headers=headers, method=method
        )
        try:
            with self.opener(request, timeout=TIMEOUT_S) as response:
                return json.loads(response.read())
        except HTTPError as e:
            raise ApiError(path, e.code, error_body(e)) from None
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            raise LabError(f"binance.us {method} {path}: {type(e).__name__}") from None

    def exchange_rules(self, symbol: str) -> dict:
        """Tick size, step size and minimum notional for `symbol`, from exchangeInfo (cached)."""
        if symbol not in self.rules:
            info = self.call("GET", "/api/v3/exchangeInfo", {"symbol": symbol}, signed=False)
            filters = {f["filterType"]: f for f in info["symbols"][0]["filters"]}
            notional = filters.get("NOTIONAL") or filters.get("MIN_NOTIONAL") or {}
            self.rules[symbol] = {
                "step": filters["LOT_SIZE"]["stepSize"],
                "min_qty": filters["LOT_SIZE"]["minQty"],
                "tick": filters["PRICE_FILTER"]["tickSize"],
                "min_notional": float(notional.get("minNotional", 0.0)),
            }
        return self.rules[symbol]

    def balances(self) -> Balances:
        """USDC as cash and each coin's free plus locked quantity."""
        assets = {
            b["asset"]: float(b["free"]) + float(b["locked"])
            for b in self.call("GET", "/api/v3/account")["balances"]
        }
        return Balances(
            assets.get(CASH, 0.0), {p: assets.get(s.removesuffix(CASH), 0.0) for p, s in SYMBOLS.items()}
        )

    def clock_skew_ms(self) -> int:
        """Exchange time minus ours, in milliseconds (a signed request is refused beyond its recvWindow)."""
        body = self.call("GET", "/api/v3/time", signed=False)
        return int(body["serverTime"]) - int(self.clock() * 1000)

    def account_summary(self) -> dict:
        """What the exchange says about the account: can it trade, its permissions and non-zero balances."""
        body = self.call("GET", "/api/v3/account")
        held = {b["asset"]: float(b["free"]) + float(b["locked"]) for b in body["balances"]}
        return {
            "can_trade": bool(body.get("canTrade")),
            "permissions": list(body.get("permissions") or []),
            "balances": {asset: amount for asset, amount in sorted(held.items()) if amount > 0.0},
        }

    def prices(self) -> dict[str, float]:
        """The latest price of each product (public endpoint)."""
        return {
            p: float(self.call("GET", "/api/v3/ticker/price", {"symbol": s}, signed=False)["price"])
            for p, s in SYMBOLS.items()
        }

    def fills(self, since: str | None) -> list[BrokerFill]:
        """Executions from `since` (all recent if None), oldest first, with fees in the log's terms.

        The exchange limits a query with both a start and an end to 24 hours, so a longer span is read in
        24-hour windows up to now. The executor passes the time of its newest logged fill, and overlap is
        harmless because fills are matched by id.
        """
        out = {}
        for product, symbol in SYMBOLS.items():
            for params in self.windows(symbol, since):
                for t in self.call("GET", "/api/v3/myTrades", params):
                    out[f"{symbol}-{t['id']}"] = trade_fill(product, symbol, t)
        return sorted(out.values(), key=lambda f: f.time)

    def windows(self, symbol: str, since: str | None) -> list[dict]:
        """The query parameters that cover `since` to now: one open query, or 24-hour windows."""
        if since is None:
            return [{"symbol": symbol, "limit": 1000}]
        start, end, step = to_ms(since), int(self.clock() * 1000), 24 * 3600 * 1000 - 1
        return [
            {"symbol": symbol, "startTime": a, "endTime": min(a + step, end), "limit": 1000}
            for a in range(start, end + 1, step + 1)
        ]

    def place(self, request: OrderRequest) -> Placement:
        """A limit order (post-only as LIMIT_MAKER) sized to the exchange's step, tick and minimum."""
        if not self.trading:
            raise LabError("binance.us adapter is read-only: build it with trading=True for a live run")
        symbol = SYMBOLS[request.product]
        rules = self.exchange_rules(symbol)
        buying = request.side == "buy"
        qty = quantize(request.qty, rules["step"], ROUND_FLOOR)
        price = quantize(request.limit, rules["tick"], ROUND_FLOOR if buying else ROUND_CEILING)
        if qty < Decimal(rules["min_qty"]) or float(qty * price) < rules["min_notional"]:
            return Placement(
                "", False, f"below the exchange minimum (quantity {qty}, notional {float(qty * price):.2f})"
            )
        params = {
            "symbol": symbol,
            "side": request.side.upper(),
            "type": "LIMIT_MAKER" if request.post_only else "LIMIT",
            "timeInForce": None if request.post_only else "GTC",
            "quantity": format(qty, "f"),
            "price": format(price, "f"),
            "newClientOrderId": request.client_id,
            "newOrderRespType": "ACK",
        }
        try:
            body = self.call("POST", "/api/v3/order", params)
        except ApiError as e:
            return Placement("", False, f"exchange refused the order: {e.message}")
        return Placement(str(body["orderId"]), True, "accepted")

    def cancel_all(self) -> int:
        """Cancel open orders on each pair (nothing in read-only mode); returns how many."""
        if not self.trading:
            return 0
        cancelled = 0
        for symbol in SYMBOLS.values():
            try:
                cancelled += len(self.call("DELETE", "/api/v3/openOrders", {"symbol": symbol}))
            except ApiError as e:
                if e.code != -2011:  # nothing open to cancel
                    raise
        return cancelled


class ApiError(LabError):
    """An error response from the exchange: its code and message, with no request detail."""

    def __init__(self, path: str, code: int, body: dict) -> None:
        """An error response, keeping the exchange's code and message (never the request)."""
        self.code, self.message = int(body.get("code", code)), str(body.get("msg", "no message"))[:200]
        super().__init__(f"binance.us {path}: HTTP {code}, code {self.code}: {self.message}")


def error_body(error: HTTPError) -> dict:
    """The JSON body of an error response, or an empty dict."""
    try:
        body = json.loads(error.read())
    except (OSError, ValueError, AttributeError):
        return {}
    return body if isinstance(body, dict) else {}


def trade_fill(product: str, symbol: str, trade: dict) -> BrokerFill:
    """One exchange trade as a log fill: a fee in USDC is the fee; one in the coin cuts the quantity.

    A buy whose commission is taken in the coin delivers fewer coins than it paid for, so the fill is booked
    at the coins actually received (at the price that keeps the cash cost right) with no separate fee. Any
    other fee asset (for example BNB) is refused: the account must not use the BNB fee discount.
    """
    qty, price, fee = float(trade["qty"]), float(trade["price"]), float(trade["commission"])
    asset, buy = trade["commissionAsset"], bool(trade["isBuyer"])
    if asset == CASH:
        fee_usd = fee
    elif buy and asset == symbol.removesuffix(CASH):
        price, qty, fee_usd = price * qty / (qty - fee), qty - fee, 0.0
    else:
        raise LabError(
            f"binance.us trade {trade['id']}: fee paid in {asset}; pay fees in {CASH} or the coin bought"
        )
    return BrokerFill(
        f"{symbol}-{trade['id']}",
        to_iso(int(trade["time"])),
        product,
        "buy" if buy else "sell",
        qty,
        price,
        fee_usd,
        str(trade.get("orderId", "")),
    )
