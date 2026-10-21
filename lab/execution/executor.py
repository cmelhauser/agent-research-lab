"""The daily executor: sync fills, reconcile, build the guard-checked order sheet, apply hard limits, place.

Deterministic code, not an agent: it follows the swarm's latest decision and the pilot plan's stop rules and
nothing else. The owner deploys it with their own key (`docs/PLAN-pilot-execution.md`). It never moves money
between accounts, never trades a product outside `Limits.products`, never places two orders for the same
product and side on one day (the client order id carries the date), and stops at the first thing it cannot
explain (a fill that does not fit the log, balances that do not match, a stale decision).
"""

from __future__ import annotations

import os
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
MAX_PRICE_MOVE = 0.30  # a price this far from the last daily close is treated as a bad quote


class Limits(NamedTuple):
    """Hard limits that live in code, not in anything the job can change at run time."""

    products: tuple[str, ...] = tuple(pilot.PRODUCTS)
    max_order: float = 0.25  # one order, as a fraction of equity
    max_daily: float = 0.50  # all of a day's orders together
    passive_bps: float = 2.0  # post-only limits sit this far inside the price
    urgent_bps: float = 100.0  # going flat crosses the price by this much, so a limit sell fills at the bids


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
    history: tuple = ()  # every swarm decision so far, for the tracking check


class Report(NamedTuple):
    """The outcome of a run: `ok` or `stopped`, why, and every order record written."""

    status: str
    notes: list[str]
    records: list[dict]


def executions(root: Path) -> list[dict]:
    """Every order the executor has recorded (placed, rejected, dry or skipped)."""
    return read_log(folder(root, pilot.RULE), LOG)


def halt_requested(root: Path, flag: bool) -> bool:
    """The kill switch: the --halt flag, LAB_HALT=1 in the environment, or a HALT file in paper/pilot/."""
    return flag or os.environ.get("LAB_HALT") == "1" or (folder(root, pilot.RULE) / "HALT").exists()


def sync_fills(root: Path, broker: Broker) -> int:
    """Record the exchange's new fills in the pilot log; returns how many were new. Raises on a misfit.

    Fills before the first deposit are not the pilot's. Each fill gets the sheet price of the order that
    produced it (`ref`), so the realised cost can be measured.
    """
    events = pilot.events_of(root)
    if not events:
        raise LabError("the pilot has no events yet: record the deposit with `lab paper fill --deposit USD`")
    known = {e["id"] for e in events if e.get("id")}
    start = max([e["time"] for e in events if e.get("id")] or [events[0]["time"]], key=pilot.when)
    refs = {r["order_id"]: r["price"] for r in executions(root) if r.get("order_id")}
    new = 0
    for item in broker.fills(start):
        if item.id in known or pilot.when(item.time) < pilot.when(events[0]["time"]):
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
                "ref": refs.get(item.order_id),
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


def unusable_price(prices: dict[str, float]) -> str | None:
    """Why no order can be sized from these prices (missing, zero, negative or not a number), or None."""
    for product, price in prices.items():
        if not price > 0:
            return f"{product} price {price} is not usable"
    return None


def doubtful_price(prices: dict[str, float], closes: pd.DataFrame) -> str | None:
    """A price far from the last close: a bad quote or a real crash, so it blocks buys but not sells."""
    for product, price in prices.items():
        seen = closes[product].dropna() if product in closes else closes.iloc[:0, 0]
        if len(seen) and abs(price / float(seen.iloc[-1]) - 1.0) > MAX_PRICE_MOVE + 1e-9:
            return f"{product} price {price} is more than {MAX_PRICE_MOVE:.0%} from the last close"
    return None


def preflight(run: Run, prices: dict[str, float], notes: list[str]) -> list[str]:
    """Cancel leftovers, sync fills and check the log, balances and decision; returns what is unexplained."""
    problems = []
    cancelled = run.broker.cancel_all()
    if cancelled:
        notes.append(f"cancelled {cancelled} leftover open order(s)")
    try:
        notes.append(f"synced {sync_fills(run.root, run.broker)} new fill(s)")
    except LabError as e:
        problems.append(f"a fill from the exchange does not fit the log ({e})")
    events = pilot.events_of(run.root)
    gap = mismatch(events, run.broker.balances(), prices)
    if gap:
        problems.append(f"balances do not match the log ({gap}); record any deposit or withdrawal")
    today = f"{pd.Timestamp(run.now).tz_convert('UTC'):%Y-%m-%d}"
    doubtful = doubtful_price(prices, run.closes)
    if doubtful:
        problems.append(doubtful)
    if run.decision["date"] != today:
        problems.append(f"the newest swarm decision is dated {run.decision['date']}, not {today}")
    return problems


def going_flat(run: Run, status: pilot.Status, events: list[dict], notes: list[str]) -> bool:
    """Whether the kill switch or a stop rule says to flatten; the reasons are added to `notes`."""
    stale = pilot.data_is_stale(run.closes, [run.decision], run.now)
    gap = pilot.tracking_gap(events, run.closes, list(run.history))
    tripped = pilot.alerts_of(status, gap, (stale, False))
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
    unusable = unusable_price(prices)
    if unusable:
        return stopped(notes, f"STOP: {unusable}")
    if not pilot.events_of(run.root):
        return stopped(notes, "STOP: the log has no deposit: record it with `lab paper fill --deposit`")
    problems = preflight(run, prices, notes)
    events = pilot.events_of(run.root)
    status = pilot.status_of(events, run.closes, prices, pd.Timestamp(today, tz="UTC"))
    flat = going_flat(run, status, events, notes)
    if problems and not flat:
        return stopped(notes, "STOP: " + "; ".join(problems))
    if problems:  # something is unexplained and the account is going flat: trust the exchange's balances
        notes.append("sell-only from the exchange's balances: " + "; ".join(problems))
        held = run.broker.balances()
        status = status._replace(
            holdings=pilot.Holdings(held.cash, dict(held.qty), status.holdings.deposited)
        )
    book = {} if flat else pilot.crypto_book(run.decision)
    orders = pilot.order_sheet(status, book, run.guard)
    return Report("stopped" if problems else "ok", notes, place_all(run, status, orders, book, today))


def place_all(
    run: Run, status: pilot.Status, orders: list[pilot.Order], book: dict[str, float], today: str
) -> list[dict]:
    """Apply the hard limits to each order and place what is left; every outcome is logged.

    A client id that was placed, refused by our own limits or left in an unknown state is not sent again
    the same day; one the exchange rejected may be retried by the next run.
    """
    past = [
        r for r in executions(run.root) if not r["dry"]
    ]  # a dry run never blocks, or counts toward, a live one
    done = {r["client_id"] for r in past if r["status"] != "rejected"}
    spent = sum(
        r["notional"] for r in past if r["date"] == today and r["status"] == "placed" and r["side"] == "buy"
    )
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
            "price": order.price,
            "notional": notional,
            "qty": notional / order.price,
            "dry": isinstance(run.broker, DryRunBroker),
        }
        record |= {"status": "refused", "message": why} if why else place_one(run, order, record, book)
        spent += notional if record["status"] == "placed" and order.side == "buy" else 0.0
        if record["status"] != "rejected":
            done.add(client_id)
        append(folder(run.root, pilot.RULE), LOG, record)
        records.append(record)
    return records


def place_one(run: Run, order: pilot.Order, record: dict, book: dict[str, float]) -> dict:
    """Send one order: passive and post-only normally, marketable when the target is flat.

    An error from the exchange call (a timeout, a reset) leaves the order's fate unknown: it is logged as
    such and the other orders still go out; the next run's cancel, fill sync and balance check settle it.
    """
    urgent = book.get(order.product, 0.0) <= 0.0
    limit = price_limit(order.price, order.side, urgent, run.limits)
    request = OrderRequest(order.product, order.side, record["qty"], limit, record["client_id"], not urgent)
    try:
        placed = run.broker.place(request)
    except LabError as e:
        return {
            "status": "unknown",
            "message": f"the exchange call failed ({e}); outcome unknown",
            "limit": limit,
        }
    return {
        "status": "placed" if placed.accepted else "rejected",
        "message": placed.message,
        "limit": limit,
        "order_id": placed.order_id,
    }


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
