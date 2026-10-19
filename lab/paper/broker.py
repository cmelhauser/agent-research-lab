"""A simulated spot broker: one cash balance, one BTC balance, fees and slippage on every fill.

No orders are ever sent anywhere. Fills happen at the price the caller passes in, moved against the
trader by the slippage, with the fee charged on the notional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

from lab.errors import LabError

DUST = 0.001  # trades smaller than this share of equity are skipped


@dataclass
class Account:
    """Cash in USD and BTC held."""

    cash: float
    btc: float = 0.0

    def equity(self, price: float) -> float:
        """Mark-to-market value in USD."""
        return self.cash + self.btc * price

    def exposure(self, price: float) -> float:
        """Share of equity held in BTC."""
        total = self.equity(price)
        return self.btc * price / total if total else 0.0


class Fill(NamedTuple):
    """One executed trade."""

    side: str
    qty: float
    price: float
    fee: float


def rebalance(
    account: Account, target: float, price: float, fee_bps: float, slippage_bps: float
) -> Fill | None:
    """Trade the account to hold `target` (0 to 1) of its equity in BTC; returns the fill, if any."""
    if not 0.0 <= target <= 1.0:
        raise LabError("target exposure must be between 0 and 1")
    equity = account.equity(price)
    delta = target * equity - account.btc * price
    if abs(delta) < DUST * equity:
        return None
    fee_rate, slip = fee_bps / 1e4, slippage_bps / 1e4
    if delta > 0:
        fill_price = price * (1 + slip)
        qty = delta / (fill_price * (1 + fee_rate))
        fee = qty * fill_price * fee_rate
        account.cash -= qty * fill_price + fee
        account.btc += qty
        return Fill("buy", qty, fill_price, fee)
    fill_price = price * (1 - slip)
    qty = min(-delta / fill_price, account.btc)
    fee = qty * fill_price * fee_rate
    account.cash += qty * fill_price - fee
    account.btc -= qty
    return Fill("sell", qty, fill_price, fee)
