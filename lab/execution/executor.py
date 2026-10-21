"""The daily executor: sync fills, reconcile, build the guard-checked order sheet, apply hard limits, place.

Deterministic code, not an agent: it follows the swarm's latest decision and the pilot plan's stop rules and
nothing else. The owner deploys it with their own key (`docs/PLAN-pilot-execution.md`). It never moves money
between accounts, never trades a product outside `Limits.products`, never places two orders for the same
product and side on one day (the client order id carries the date), and stops at the first thing it cannot
explain (a fill that does not fit the log, balances that do not match, a stale decision).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.errors import LabError
from lab.execution.broker import Balances, Broker, DryRunBroker, OrderRequest
from lab.paper import pilot
from lab.paper.runner import append, folder, read_log

LOG = "executions.jsonl"


class Limits(NamedTuple):
    """Hard limits that live in code, not in anything the job can change at run time."""

    products: tuple[str, ...] = tuple(pilot.PRODUCTS)
    max_order: float = 0.25  # one order, as a fraction of equity
    max_daily: float = 0.50  # all of a day's orders together
    passive_bps: float = 2.0  # post-only limits sit this far inside the price
    urgent_bps: float = 10.0  # going flat crosses the price by this much so it fills


class Run(NamedTuple):
    """What one executor run is given."""

    root: Path
    broker: Broker
    closes: pd.DataFrame
    decision: dict
    guard: Callable
    now: datetime
    limits: Limits = Limits()
    halt: bool = False


class Report(NamedTuple):
    """The outcome of a run: `ok` or `stopped`, why, and every order record written."""

    status: str
    notes: list[str]
    records: list[dict]


def executions(root: Path) -> list[dict]:
    """Every order the executor has recorded (placed, rejected, dry or skipped)."""
    return read_log(folder(root, pilot.RULE), LOG)


def sync_fills(root: Path, broker: Broker) -> int:
    """Record the exchange's new fills in the pilot log; returns how many were new. Raises on a misfit."""
    events = pilot.events_of(root)
    known = {e["id"] for e in events if e.get("id")}
    times = [e["time"] for e in events if e.get("id")]
    new = 0
    for item in broker.fills(max(times) if times else None):
        if item.id in known:
            continue
        pilot.record(
            root,
            {
                "kind": "fill",
                "time": item.time,
                "product": item.product,
                "side": item.side,
                "qty": item.qty,
                "price": item.price,
                "fee": item.fee,
                "ref": None,
                "id": item.id,
                "source": "exchange",
            },
        )
        known.add(item.id)
        new += 1
    return new


def mismatch(events: list[dict], balances: Balances, prices: dict[str, float]) -> str | None:
    """Why the exchange's balances differ from what the log says, or None if they agree closely."""
    held = pilot.holdings(events)
    tolerance = max(1.0, 0.005 * pilot.value(held, prices))
    if abs(held.cash - balances.cash) > tolerance:
        return f"cash: log {held.cash:,.2f}, exchange {balances.cash:,.2f}"
    for product, quantity in held.qty.items():
        gap = abs(quantity - balances.qty.get(product, 0.0)) * prices[product]
        if gap > tolerance:
            return f"{product}: log {quantity:.8f}, exchange {balances.qty.get(product, 0.0):.8f}"
    return None


def price_limit(price: float, side: str, urgent: bool, limits: Limits) -> float:
    """A passive limit just inside the price, or a marketable one just through it when going flat."""
    inside = 1.0 if side == "sell" else -1.0  # a sell rests above the price, a buy below it
    bps = -limits.urgent_bps if urgent else limits.passive_bps
    return price * (1.0 + inside * bps / 1e4)


def stopped(notes: list[str], why: str) -> Report:
    """A stopped run: nothing further is attempted."""
    return Report("stopped", [*notes, why], [])


def preflight(run: Run, today: str, prices: dict[str, float], notes: list[str]) -> str | None:
    """Cancel leftovers, sync fills and check the log, balances and decision; returns why to stop, or None."""
    cancelled = run.broker.cancel_all()
    if cancelled:
        notes.append(f"cancelled {cancelled} leftover open order(s)")
    try:
        notes.append(f"synced {sync_fills(run.root, run.broker)} new fill(s)")
    except LabError as e:
        return f"STOP: a fill from the exchange does not fit the log ({e})"
    events = pilot.events_of(run.root)
    if not events:
        return "STOP: the log has no deposit: record it with `lab paper fill --deposit`"
    gap = mismatch(events, run.broker.balances(), prices)
    if gap:
        return f"STOP: balances do not match the log ({gap}); record any deposit or withdrawal"
    if run.decision["date"] != today:
        return f"STOP: the newest swarm decision is dated {run.decision['date']}, not {today}"
    return None


def going_flat(run: Run, status: pilot.Status, notes: list[str]) -> bool:
    """Whether the kill switch or a stop rule says to flatten; the reasons are added to `notes`."""
    stale = pilot.data_is_stale(run.closes, [run.decision], run.now)
    tripped = pilot.alerts_of(status, None, (stale, False))
    notes += [f"{a.level} {a.rule}: {a.message}" for a in tripped]
    flat = run.halt or any(a.level == "stop" for a in tripped)
    if flat:
        notes.append("going flat: " + ("kill switch" if run.halt else "a stop rule is tripped"))
    return flat


def run_once(run: Run) -> Report:
    """One executor run: read, reconcile, decide, then place (or only describe, with a dry-run broker)."""
    notes: list[str] = []
    today = f"{pd.Timestamp(run.now).tz_convert('UTC'):%Y-%m-%d}"
    prices = run.broker.prices()
    why = preflight(run, today, prices, notes)
    if why:
        return stopped(notes, why)
    status = pilot.status_of(pilot.events_of(run.root), run.closes, prices, pd.Timestamp(today, tz="UTC"))
    book = {} if going_flat(run, status, notes) else pilot.crypto_book(run.decision)
    orders = pilot.order_sheet(status, book, run.guard)
    return Report("ok", notes, place_all(run, status, orders, book, today))


def place_all(
    run: Run, status: pilot.Status, orders: list[pilot.Order], book: dict[str, float], today: str
) -> list[dict]:
    """Apply the hard limits to each order and place what is left; every outcome is logged."""
    past = [
        r for r in executions(run.root) if not r["dry"]
    ]  # a dry run never blocks, or counts toward, a live one
    done = {r["client_id"] for r in past}
    spent = sum(r["notional"] for r in past if r["date"] == today and r["status"] == "placed")
    records = []
    for order in orders:
        client_id = client_id_for(run, order, book, today)
        if client_id in done:
            continue  # already handled: an hourly run must not repeat or log the day's orders
        notional, why = allowance(run, status, order, spent)
        record = {
            "date": today,
            "time": pd.Timestamp(run.now).isoformat(),
            "client_id": client_id,
            "product": order.product,
            "side": order.side,
            "notional": notional,
            "qty": notional / order.price,
            "dry": isinstance(run.broker, DryRunBroker),
        }
        record |= {"status": "refused", "message": why} if why else place_one(run, order, record, book)
        spent += notional if record["status"] == "placed" and order.side == "buy" else 0.0
        done.add(client_id)
        append(folder(run.root, pilot.RULE), LOG, record)
        records.append(record)
    return records


def place_one(run: Run, order: pilot.Order, record: dict, book: dict[str, float]) -> dict:
    """Send one order: passive and post-only normally, marketable when the target is flat."""
    urgent = book.get(order.product, 0.0) <= 0.0
    limit = price_limit(order.price, order.side, urgent, run.limits)
    request = OrderRequest(order.product, order.side, record["qty"], limit, record["client_id"], not urgent)
    placed = run.broker.place(request)
    return {"status": "placed" if placed.accepted else "rejected", "message": placed.message, "limit": limit}


def client_id_for(run: Run, order: pilot.Order, book: dict[str, float], today: str) -> str:
    """One id per product and side per day; a flatten gets an hourly id so an earlier sell cannot block it."""
    if order.side == "sell" and book.get(order.product, 0.0) <= 0.0:
        return f"{today}-{pd.Timestamp(run.now).hour:02d}-{order.product}-flat"
    return f"{today}-{order.product}-{order.side}"


def allowance(run: Run, status: pilot.Status, order: pilot.Order, spent: float) -> tuple[float, str | None]:
    """The notional that may be placed, and why not (guard, product list, no allowance left).

    Sells are never clamped: the limits cap how fast risk is added and must never slow a flatten. A buy is cut
    to the single-order limit and to what is left of the daily total, so the book builds over a few days.
    """
    if not order.allowed:
        return 0.0, f"the order guard blocked it ({order.reason})"
    if order.product not in run.limits.products:
        return 0.0, f"{order.product} is not on the product list"
    if order.side == "sell":
        return order.notional, None
    room = min(run.limits.max_order * status.equity, run.limits.max_daily * status.equity - spent)
    notional = min(order.notional, room)
    if notional < pilot.MIN_ORDER:
        return 0.0, "no allowance left today (single-order and daily limits)"
    return notional, None
