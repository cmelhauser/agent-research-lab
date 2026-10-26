"""A crypto account on Alpaca's **paper** environment, standing in for the Binance.US pilot (a `Broker`).

The owner keeps one Alpaca paper account for crypto and one for stocks and ETFs, and wants the crypto account
tracked as though it were the Binance account. So this adapter speaks the executor's language: the same
products (BTC-USD, ETH-USD, SOL-USD), cash in dollars, fills with a fee in the log's terms, limit orders with
client ids, balances for the reconciliation. The same daily executor, stop rules, kill switch, pilot log,
shortfall report and tracking gap therefore apply unchanged. The Alpaca adapter underneath knows the paper
host only.

Fees: Alpaca's first crypto tier charges 15 bps to makers and 25 bps to takers. A buy's fee is taken in the
coin received, so a buy is booked at the coins actually received (at the price that keeps the cash cost right)
with no separate fee, as the Binance adapter does; a sell's fee is taken in dollars. The fee rate is a stated
assumption (the taker rate, the conservative one), because the orders endpoint does not report it.
"""

from __future__ import annotations

from lab.execution.alpaca import Alpaca
from lab.execution.broker import Balances, BrokerFill, OrderRequest, Placement

SYMBOLS = {"BTC-USD": "BTC/USD", "ETH-USD": "ETH/USD", "SOL-USD": "SOL/USD"}
PRODUCT = {symbol: product for product, symbol in SYMBOLS.items()}
HELD_AS = {
    symbol.replace("/", ""): product for product, symbol in SYMBOLS.items()
}  # positions drop the slash
FEE_RATE = 0.0025  # the taker rate of the first tier
LOOKBACK_DAYS = (
    1  # orders are listed from their submission time; overlap is harmless because fills are matched by id
)


def number(value: object) -> str:
    """A price or quantity as a plain decimal string without a trailing zero tail."""
    return f"{float(value):.9f}".rstrip("0").rstrip(".")


class AlpacaCrypto:
    """The executor's broker on an Alpaca paper account that trades crypto."""

    def __init__(self, paper: Alpaca) -> None:
        """A broker over an Alpaca adapter built for the crypto paper account."""
        self.paper = paper

    def __repr__(self) -> str:
        """A description that shows the adapter's mode and hides the credentials."""
        return f"AlpacaCrypto({self.paper!r})"

    def balances(self) -> Balances:
        """Dollars of cash and each coin's held quantity."""
        held = {HELD_AS[s]: float(p["qty"]) for s, p in self.paper.positions().items() if s in HELD_AS}
        return Balances(self.paper.account_summary()["cash"], {p: held.get(p, 0.0) for p in SYMBOLS})

    def prices(self) -> dict[str, float]:
        """The midpoint of the latest quote of each pair."""
        quotes = self.paper.crypto_quotes(tuple(SYMBOLS.values()))
        return {
            PRODUCT[s]: (bid + ask) / 2.0 if bid > 0 and ask > 0 else max(bid, ask)
            for s, (bid, ask) in quotes.items()
        }

    def fills(self, since: str | None) -> list[BrokerFill]:
        """Filled (or part-filled) crypto orders from `since` on, oldest first, in the log's terms."""
        params = {"status": "closed", "limit": 500, "direction": "asc", "after": since}
        out = []
        for order in self.paper.orders(params):
            if order["symbol"] in PRODUCT and float(order.get("filled_qty") or 0.0) > 0.0:
                out.append(booked(order))
        return out

    def place(self, request: OrderRequest) -> Placement:
        """A GTC limit order for a quantity of coin at a price (Alpaca crypto has no post-only flag)."""
        return self.paper.submit(
            {
                "symbol": SYMBOLS[request.product],
                "side": request.side,
                "type": "limit",
                "time_in_force": "gtc",
                "qty": number(request.qty),
                "limit_price": number(request.limit),
                "client_order_id": request.client_id,
            }
        )

    def cancel_all(self) -> int:
        """Cancel every open order; returns how many."""
        return self.paper.cancel_open()


def booked(order: dict) -> BrokerFill:
    """One filled order as a log fill: a buy at the coins received after the fee, a sell with a dollar fee."""
    qty, price = float(order["filled_qty"]), float(order["filled_avg_price"])
    if order["side"] == "buy":
        received = qty * (1.0 - FEE_RATE)
        qty, price, fee = received, price * qty / received, 0.0
    else:
        fee = FEE_RATE * qty * price
    return BrokerFill(
        f"{order['id']}",
        str(order.get("filled_at") or order["submitted_at"]),
        PRODUCT[order["symbol"]],
        order["side"],
        qty,
        price,
        fee,
        str(order["id"]),
    )
