"""The ETF sleeves on Alpaca's **paper** account: today's order sheet and, when asked, small paper orders.

The target is the weights the `diversifier-etf` paper account holds after its latest decision
(`paper/diversifier-etf/equity.jsonl`), applied to the Alpaca paper account's equity. Orders are fractional
day market orders by dollar amount, sells first, skipping moves smaller than a dollar or than the band. A
client order id carries the date, symbol and side, so Alpaca refuses a repeat. The adapter talks to the paper
host only, so this cannot reach real money; it exists to exercise the ETF lane end to end before it is
trusted.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from lab.errors import LabError
from lab.execution.alpaca import Alpaca
from lab.paper.runner import append, folder, read_log

RULE = "etf-alpaca"
SOURCE = "diversifier-etf"
MIN_ORDER = 1.0  # Alpaca's smallest fractional order, in dollars
BAND = 0.02  # skip a rebalance smaller than this share of equity (unless the target is zero)


class EtfOrder(NamedTuple):
    """One line of the paper order sheet."""

    symbol: str
    side: str
    notional: float
    client_id: str


def target_weights(root: Path) -> tuple[str, dict[str, float]]:
    """The date and weights of the diversifier-etf account's newest decision."""
    rows = read_log(folder(root, SOURCE), "equity.jsonl")
    if not rows:
        raise LabError("the diversifier-etf account has no decision yet: run `lab paper run --account etf`")
    return rows[-1]["date"], {s: float(w) for s, w in rows[-1]["weights"].items()}


def order_sheet(
    equity: float, positions: dict[str, dict], weights: dict[str, float], today: str
) -> list[EtfOrder]:
    """Orders that move the account to the weights, sells first; a position outside the weights is closed."""
    orders = []
    for symbol in sorted(set(weights) | set(positions)):
        target = weights.get(symbol, 0.0) * equity
        current = positions.get(symbol, {}).get("market_value", 0.0)
        diff = target - current
        flat = target <= 0.0
        if abs(diff) < MIN_ORDER or (abs(diff) < BAND * equity and not flat):
            continue
        side = "buy" if diff > 0 else "sell"
        notional = diff if diff > 0 else min(-diff, current)
        orders.append(EtfOrder(symbol, side, round(notional, 2), f"{today}-{symbol.replace('/', '')}-{side}"))
    return sorted(orders, key=lambda o: o.side != "sell")


def rebalance(root: Path, paper: Alpaca, today: str, send: bool) -> list[dict]:
    """Print-ready records of the sheet; with `send`, place each order on the paper account and log it."""
    date, weights = target_weights(root)
    account = paper.account_summary()
    if account["blocked"]:
        raise LabError("the paper account is blocked from trading")
    orders = order_sheet(account["equity"], paper.positions(), weights, today)
    if send and orders and not paper.clock()["is_open"]:
        raise LabError("the market is closed; fractional paper orders are sent only while it is open")
    records = []
    for order in orders:
        record = {**order._asdict(), "target_date": date, "sent": send}
        if send:
            placed = paper.place_order(order.symbol, order.side, order.notional, order.client_id)
            record |= {"order_id": placed.order_id, "accepted": placed.accepted, "message": placed.message}
            append(folder(root, RULE), "orders.jsonl", record)
        records.append(record)
    return records
