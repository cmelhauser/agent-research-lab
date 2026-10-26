"""The small interface the executor needs from an exchange: one adapter per venue, plus a dry-run wrapper.

Products are the pilot's names (`BTC-USD`, `ETH-USD`); an adapter maps them to the venue's symbols (for
example `BTCUSDC`) and treats the venue's dollar stablecoin as cash at 1:1. An adapter holds the venue key,
which only the owner's deployment ever supplies; nothing in this package reads, prints or stores one.
"""

from __future__ import annotations

from typing import NamedTuple, Protocol


class Balances(NamedTuple):
    """Cash in dollars and coin quantities as the exchange reports them."""

    cash: float
    qty: dict[str, float]


class BrokerFill(NamedTuple):
    """One execution reported by the exchange; `id` is the exchange's own fill id."""

    id: str
    time: str
    product: str
    side: str
    qty: float
    price: float
    fee: float
    order_id: str = ""  # the order this fill belongs to


class OrderRequest(NamedTuple):
    """A limit order to place; `client_id` makes a retry harmless and `post_only` keeps it a maker order."""

    product: str
    side: str
    qty: float
    limit: float
    client_id: str
    post_only: bool


class Placement(NamedTuple):
    """What the exchange said about a new order."""

    order_id: str
    accepted: bool
    message: str


class Broker(Protocol):
    """What the executor calls. Reads need a view key; `place` and `cancel_all` need a trade key."""

    def balances(self) -> Balances:
        """Cash and coins now."""

    def prices(self) -> dict[str, float]:
        """The latest price of each product."""

    def fills(self, since: str | None) -> list[BrokerFill]:
        """Executions at or after the ISO time `since` (all if None), oldest first."""

    def place(self, request: OrderRequest) -> Placement:
        """Place a limit order."""

    def cancel_all(self) -> int:
        """Cancel every open order; returns how many."""


class DryRunBroker:
    """Reads through to a real broker but never places or cancels: orders are only described."""

    def __init__(self, inner: Broker) -> None:
        """Wrap `inner` so that orders are described and never sent."""
        self.inner = inner

    def balances(self) -> Balances:
        """The inner broker's balances."""
        return self.inner.balances()

    def prices(self) -> dict[str, float]:
        """The inner broker's prices."""
        return self.inner.prices()

    def fills(self, since: str | None) -> list[BrokerFill]:
        """The inner broker's fills."""
        return self.inner.fills(since)

    def place(self, request: OrderRequest) -> Placement:
        """Pretend to place: nothing is sent."""
        what = f"{request.side} {request.qty:.8f} {request.product} at {request.limit:,.2f}"
        return Placement(f"dry-{request.client_id}", True, f"dry run: {what} post_only={request.post_only}")

    def cancel_all(self) -> int:
        """Nothing is cancelled in a dry run."""
        return 0
