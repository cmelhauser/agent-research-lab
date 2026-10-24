"""The whole swarm book on the Alpaca **paper** account for the trial period (owner's decision, 2026-10-23).

The target is the swarm's latest decision (`paper/swarm/decisions.jsonl`): its crypto and ETF rows as
fractions of equity (already scaled by the floor-aware sizer, and empty while the intraday guard has fired)
plus the SOL satellite (`pilot.with_sleeves`). Crypto trades around the clock as GTC notional orders; stocks
and ETFs trade as day notional orders only while the market is open, so a closed market defers those rows and
not the crypto ones. Orders are sells first, skip moves inside the band, and carry a client id per day,
symbol and side, so a repeat is refused and an hourly run does nothing twice. Every run appends the account's
equity to `equity.jsonl` and `track` compares it with the lab's simulated `swarm` account. The adapter knows
the paper host only: nothing here can reach real money.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from lab.errors import LabError
from lab.execution.alpaca import Alpaca
from lab.execution.etf_sleeve import EtfOrder, order_sheet
from lab.paper import pilot
from lab.paper.runner import append, append_dated, folder, read_log

RULE = "swarm-alpaca"
SWARM = "swarm"
CRYPTO = {"BTC-USD": "BTC/USD", "ETH-USD": "ETH/USD", "SOL-USD": "SOL/USD"}
HELD_AS = {
    symbol.replace("/", ""): symbol for symbol in CRYPTO.values()
}  # Alpaca lists a crypto position as BTCUSD
TRACKING_LIMIT = 0.02  # percentage points of return before the paper account is flagged as off the swarm


class Target(NamedTuple):
    """The swarm's wish for one day."""

    date: str
    weights: dict[str, float]  # Alpaca symbol -> fraction of equity


def target(root: Path) -> Target:
    """The newest swarm decision as Alpaca symbols, with the SOL satellite added."""
    decisions = pilot.with_sleeves(root, read_log(folder(root, SWARM), "decisions.jsonl"))
    if not decisions:
        raise LabError("no swarm decision yet: run `lab paper run --account all` first")
    latest = decisions[-1]
    weights = {CRYPTO.get(name, name): float(w) for name, w in latest["book"].items()}
    if latest.get("guard") != "fired":
        for name, weight in latest.get("sleeves", {}).items():
            symbol = CRYPTO[name]
            weights[symbol] = weights.get(symbol, 0.0) + weight * float(latest["scale"])
    return Target(latest["date"], weights)


def held_by_symbol(positions: dict[str, dict]) -> dict[str, dict]:
    """Positions keyed by the symbol the order sheet uses (BTCUSD back to BTC/USD)."""
    return {HELD_AS.get(symbol, symbol): value for symbol, value in positions.items()}


def sendable(orders: list[EtfOrder], market_open: bool) -> tuple[list[EtfOrder], list[EtfOrder]]:
    """(orders to send now, orders deferred): stock and ETF orders wait for the open, crypto does not."""
    now = [o for o in orders if market_open or o.symbol in CRYPTO.values()]
    return now, [o for o in orders if o not in now]


def affordable(orders: list[EtfOrder], cash: float) -> tuple[list[EtfOrder], list[EtfOrder]]:
    """(orders to send, buys that wait): sells always go; a buy goes only while cash covers it."""
    left, now, waiting = cash, [], []
    for order in orders:
        if order.side == "buy" and order.notional > left + 1e-9:
            waiting.append(order)
            continue
        left -= order.notional if order.side == "buy" else 0.0
        now.append(order)
    return now, waiting


def already_sent(root: Path, today: str) -> set[str]:
    """Client ids that were accepted earlier today and must not be sent again."""
    rows = read_log(folder(root, RULE), "orders.jsonl")
    return {r["client_id"] for r in rows if r["client_id"].startswith(today) and r.get("accepted")}


def plan(
    root: Path, paper: Alpaca, today: str, send: bool
) -> tuple[Target, list[EtfOrder], list[EtfOrder], list[EtfOrder]]:
    """The day's target and its orders split into (send now, deferred for the market, waiting for cash)."""
    wanted = target(root)
    account = paper.account_summary()
    if account["blocked"]:
        raise LabError("the paper account is blocked from trading")
    append_dated(folder(root, RULE), "equity.jsonl", {"date": today, "equity": account["equity"]})
    orders = order_sheet(account["equity"], held_by_symbol(paper.positions()), wanted.weights, today)
    done = already_sent(root, today)
    orders = [o for o in orders if o.client_id not in done]
    if not send:
        return wanted, orders, [], []
    market_open = paper.clock()["is_open"] if orders else False
    now, deferred = sendable(orders, market_open)
    now, waiting = affordable(now, account["cash"])
    return wanted, now, deferred, waiting


def rebalance(root: Path, paper: Alpaca, today: str, send: bool) -> list[dict]:
    """Records of the day's sheet; with `send`, place what can be placed now and log every outcome."""
    wanted, now, deferred, waiting = plan(root, paper, today, send)
    records = []
    for order in now:
        record = {**order._asdict(), "target_date": wanted.date, "sent": send}
        if send:
            placed = paper.place_order(order.symbol, order.side, order.notional, order.client_id)
            record |= {"order_id": placed.order_id, "accepted": placed.accepted, "message": placed.message}
            append(folder(root, RULE), "orders.jsonl", record)
        records.append(record)
    for group, reason in (
        (deferred, "deferred: market closed"),
        (waiting, "deferred: cash comes from sells not yet filled"),
    ):
        records += [
            {**o._asdict(), "target_date": wanted.date, "sent": False, "message": reason} for o in group
        ]
    return records


class Tracking(NamedTuple):
    """The Alpaca paper account against the lab's simulated swarm account, from the first Alpaca snapshot."""

    start: str
    end: str
    alpaca: float
    swarm: float | None

    @property
    def gap(self) -> float | None:
        """Alpaca return minus the swarm's, as a fraction."""
        return None if self.swarm is None else self.alpaca - self.swarm

    @property
    def off(self) -> bool:
        """Whether the gap is beyond the tracking limit."""
        return self.gap is not None and abs(self.gap) > TRACKING_LIMIT


def track(root: Path) -> Tracking | None:
    """Alpaca equity growth since its first snapshot beside the swarm account's over the same dates."""
    mine = read_log(folder(root, RULE), "equity.jsonl")
    if len(mine) < 2:
        return None
    theirs = {r["date"]: r["equity"] for r in read_log(folder(root, SWARM), "equity.jsonl")}
    start, end = mine[0], mine[-1]
    swarm = None
    if start["date"] in theirs and end["date"] in theirs:
        swarm = theirs[end["date"]] / theirs[start["date"]] - 1.0
    return Tracking(start["date"], end["date"], end["equity"] / start["equity"] - 1.0, swarm)


def tracking_text(found: Tracking | None) -> str:
    """The tracking report as text."""
    if found is None:
        return "Alpaca paper tracking: fewer than two daily snapshots yet."
    swarm = "n/a" if found.swarm is None else f"{found.swarm:+.2%}"
    gap = "n/a" if found.gap is None else f"{found.gap * 100:+.2f} points"
    flag = "  OFF: more than 2 points from the swarm account" if found.off else ""
    return (
        f"Alpaca paper {found.start} to {found.end}: account {found.alpaca:+.2%}, swarm account {swarm}, "
        f"gap {gap}{flag}"
    )
