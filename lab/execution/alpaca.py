"""The Alpaca **paper** adapter for the ETF sleeves (`docs/PLAN-pilot-own-capital.md` section 12).

Alpaca is a regular brokerage with a documented API and a free paper environment. This adapter talks only to
the paper trading host: there is no live option, so a live account needs new code and a new review. It starts
read-only, like the Binance.US adapter: `place_order` refuses unless it was built with `trading=True`, which
nothing does yet. The key and secret come from the deployment's environment (`ALPACA_API_KEY`,
`ALPACA_API_SECRET`), live only in this object, are never printed or put in an error message, and `repr`
hides them. Requests are never retried here: an order carries a client order id, and a blind retry is not
safe.

Fractional shares are ordered by dollar amount (`notional`) as day market orders, which is the combination
Alpaca documents for fractional trading. Quotes come from the free IEX feed.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from lab.errors import LabError
from lab.execution.binance_us import Credentials, error_body
from lab.execution.broker import Placement

TRADING_BASE = "https://paper-api.alpaca.markets"  # the only trading host this adapter knows
DATA_BASE = "https://data.alpaca.markets"
TIMEOUT_S = 15.0
KEY_ENV, SECRET_ENV = "ALPACA_API_KEY", "ALPACA_API_SECRET"
CRYPTO_KEY_ENV, CRYPTO_SECRET_ENV = "ALPACA_CRYPTO_API_KEY", "ALPACA_CRYPTO_API_SECRET"
ACCOUNT_ENV, CRYPTO_ACCOUNT_ENV = "ALPACA_ACCOUNT_NUMBER", "ALPACA_CRYPTO_ACCOUNT_NUMBER"
SLEEVE_TICKERS = ("BIL", "DBMF", "PDBC", "SPY")


class AlpacaError(LabError):
    """An error response from Alpaca: its code and message, with no request detail."""

    def __init__(self, path: str, status: int, body: dict) -> None:
        """An error response, keeping only the HTTP status and Alpaca's message (never the request)."""
        self.status, self.message = status, str(body.get("message", "no message"))[:200]
        super().__init__(f"alpaca {path}: HTTP {status}: {self.message}")


class Alpaca:
    """Account, clock, positions, quotes and (when allowed) orders on Alpaca's paper environment."""

    def __init__(
        self, credentials: Credentials, *, trading: bool = False, opener: Callable = urlopen
    ) -> None:
        """An adapter for the paper account behind `credentials`; read-only unless `trading`."""
        self.credentials, self.trading, self.opener = credentials, trading, opener

    def __repr__(self) -> str:
        """A description that shows the mode and hides the credentials."""
        return f"Alpaca(paper, trading={self.trading})"

    def call(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        body: dict | None = None,
        *,
        market_data: bool = False,
    ) -> Any:
        """One request; the JSON body, or a `LabError` that never contains the key or secret."""
        query = urlencode({k: v for k, v in (params or {}).items() if v is not None})
        base = DATA_BASE if market_data else TRADING_BASE
        headers = {
            "APCA-API-KEY-ID": self.credentials.key,
            "APCA-API-SECRET-KEY": self.credentials.secret,
            "Accept": "application/json",
        }
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = Request(f"{base}{path}?{query}" if query else f"{base}{path}", data, headers, method=method)
        try:
            with self.opener(request, timeout=TIMEOUT_S) as response:
                return json.loads(response.read())
        except HTTPError as e:
            raise AlpacaError(path, e.code, error_body(e)) from None
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
            raise LabError(f"alpaca {method} {path}: {type(e).__name__}") from None

    def account_summary(self) -> dict:
        """What the paper account says: status, equity, cash, buying power and any block flags."""
        body = self.call("GET", "/v2/account")
        return {
            "number": str(body.get("account_number", "")),
            "status": str(body.get("status", "unknown")),
            "equity": float(body["equity"]),
            "cash": float(body["cash"]),
            "buying_power": float(body["buying_power"]),
            "blocked": bool(body.get("trading_blocked") or body.get("account_blocked")),
        }

    def clock(self) -> dict:
        """Whether the market is open and when it next opens or closes."""
        body = self.call("GET", "/v2/clock")
        return {
            "is_open": bool(body["is_open"]),
            "next_open": str(body["next_open"]),
            "next_close": str(body["next_close"]),
        }

    def positions(self) -> dict[str, dict]:
        """Open positions by symbol: quantity and market value."""
        return {
            p["symbol"]: {"qty": float(p["qty"]), "market_value": float(p["market_value"])}
            for p in self.call("GET", "/v2/positions")
        }

    def quotes(self, symbols: tuple[str, ...]) -> dict[str, tuple[float, float]]:
        """The latest (bid, ask) of each symbol from the free IEX feed; (0, 0) when there is no quote."""
        body = self.call(
            "GET",
            "/v2/stocks/quotes/latest",
            {"symbols": ",".join(symbols), "feed": "iex"},
            market_data=True,
        )["quotes"]
        return {
            s: (float(body.get(s, {}).get("bp", 0.0)), float(body.get(s, {}).get("ap", 0.0))) for s in symbols
        }

    def place_order(self, symbol: str, side: str, notional: float, client_order_id: str) -> Placement:
        """A day market order for a dollar amount of `symbol` (fractional shares); refused unless trading."""
        if not self.trading:
            raise LabError("alpaca adapter is read-only: build it with trading=True for paper orders")
        order = {
            "symbol": symbol,
            "side": side,
            "type": "market",
            "time_in_force": "gtc" if "/" in symbol else "day",  # crypto orders cannot be day orders
            "notional": f"{notional:.2f}",
            "client_order_id": client_order_id,
        }
        try:
            body = self.call("POST", "/v2/orders", body=order)
        except AlpacaError as e:
            return Placement("", False, f"alpaca refused the order: {e.message}")
        return Placement(str(body["id"]), True, str(body.get("status", "accepted")))

    def submit(self, order: dict) -> Placement:
        """Send any order body to the paper account as it is; refused unless trading."""
        if not self.trading:
            raise LabError("alpaca adapter is read-only: build it with trading=True for paper orders")
        try:
            body = self.call("POST", "/v2/orders", body=order)
        except AlpacaError as e:
            return Placement("", False, f"alpaca refused the order: {e.message}")
        return Placement(str(body["id"]), True, str(body.get("status", "accepted")))

    def orders(self, params: dict[str, Any]) -> list[dict]:
        """Orders matching the query (status, after, limit, direction...)."""
        return list(self.call("GET", "/v2/orders", params))

    def cancel_open(self) -> int:
        """Cancel every open order on the paper account; returns how many (nothing unless trading)."""
        if not self.trading:
            return 0
        return len(self.call("DELETE", "/v2/orders"))

    def crypto_quotes(self, symbols: tuple[str, ...]) -> dict[str, tuple[float, float]]:
        """The latest (bid, ask) of each crypto pair; (0, 0) when there is no quote."""
        body = self.call(
            "GET", "/v1beta3/crypto/us/latest/quotes", {"symbols": ",".join(symbols)}, market_data=True
        )["quotes"]
        return {
            s: (float(body.get(s, {}).get("bp", 0.0)), float(body.get(s, {}).get("ap", 0.0))) for s in symbols
        }
