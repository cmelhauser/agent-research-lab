"""Own-capital pilot tools (`docs/PLAN-pilot-own-capital.md`): order sheet, fill log, pilot report and alerts.

No orders, no keys. The owner places each order by hand on Coinbase and records the fill here. Everything the
tools know about the pilot comes from the append-only `paper/pilot/fills.jsonl` (deposits, withdrawals and
fills), so holdings and equity are always recomputed from what the owner actually did. The target is the
swarm's latest book (`paper/swarm/decisions.jsonl`), crypto rows only, as fractions of the pilot's equity (the
rest is cash). The floor-aware sizer's scale is applied by default, so the pilot trades the same book a prop
account would. Each proposed order is run through the promoted `rules-guard-v2` with the pilot's own limits
before it is shown as allowed.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.errors import LabError
from lab.paper.runner import append, folder, read_log
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY
from lab.research.report import markdown_table

RULE = "pilot"
PRODUCTS = {"BTC-USD": DAILY, "ETH-USD": ETH_DAILY}
GUARD = Path("agents/rules-guard-v2/tools/guard.py")
BAND = 0.02  # skip a rebalance smaller than this share of equity (unless the target is flat)
MIN_ORDER = 10.0  # dollars
DAILY_LOSS, REVIEW_DRAWDOWN, STOP_DRAWDOWN = 0.03, 0.10, 0.20
TRACKING_LIMIT, TRACKING_DAYS, IDLE_DAYS = 0.02, 28, 3
EPS = 1e-9
CASH_KINDS = ("deposit", "withdrawal")
KINDS = ("fill", "reset", *CASH_KINDS)
# The guard's rules read as the pilot's: its 60% daily guard is the 3% loss, its trailing floor the 20% stop.
RULES = {
    "daily_cap": DAILY_LOSS / 0.6,
    "floor": STOP_DRAWDOWN,
    "floor_model": "trailing",
    "max_gross": 1.0,
    "small_cap_limit": 0.0,
}


class Holdings(NamedTuple):
    """What the pilot account holds after some events."""

    cash: float
    qty: dict[str, float]
    deposited: float


class Status(NamedTuple):
    """The pilot's numbers at one moment."""

    equity: float
    deposited: float
    peak: float
    day_start: float
    holdings: Holdings
    prices: dict[str, float]


def events_of(root: Path) -> list[dict]:
    """Every deposit, withdrawal and fill, in the order recorded."""
    return read_log(folder(root, RULE), "fills.jsonl")


def holdings(events: list[dict], until: pd.Timestamp | None = None) -> Holdings:
    """Cash, coin quantities and net deposits after the events up to `until` (all of them if None)."""
    cash, deposited, qty = 0.0, 0.0, dict.fromkeys(PRODUCTS, 0.0)
    for event in events:
        if until is not None and pd.Timestamp(event["time"]) >= until:
            continue
        if event["kind"] == "fill":
            sign = 1.0 if event["side"] == "buy" else -1.0
            qty[event["product"]] += sign * event["qty"]
            cash -= sign * event["qty"] * event["price"] + event["fee"]
        elif event["kind"] in CASH_KINDS:
            flow = event["usd"] if event["kind"] == "deposit" else -event["usd"]
            cash, deposited = cash + flow, deposited + flow
    return Holdings(cash, qty, deposited)


def record(root: Path, event: dict) -> dict:
    """Validate one event against the holdings so far and append it; returns the stored row."""
    held = holdings(events_of(root))
    kind = event["kind"]
    if kind not in KINDS:
        raise LabError(f"unknown event kind {kind!r}: expected one of {KINDS}")
    if kind == "fill":
        if event["product"] not in PRODUCTS or event["side"] not in ("buy", "sell"):
            raise LabError(f"fill: product must be one of {sorted(PRODUCTS)} and side buy or sell")
        if min(event["qty"], event["price"]) <= 0 or event["fee"] < 0:
            raise LabError("fill: quantity and price must be positive and the fee not negative")
        if event["side"] == "sell" and event["qty"] > held.qty[event["product"]] + EPS:
            raise LabError(
                f"fill: selling {event['qty']} {event['product']} but only {held.qty[event['product']]} held"
            )
        if event["side"] == "buy" and event["qty"] * event["price"] + event["fee"] > held.cash + 0.01:
            raise LabError(f"fill: costs more than the {held.cash:,.2f} cash held (record the deposit first)")
    elif kind in CASH_KINDS and (
        event["usd"] <= 0 or (kind == "withdrawal" and event["usd"] > held.cash + 0.01)
    ):
        raise LabError(f"{kind}: needs a positive amount, and a withdrawal at most the cash held")
    append(folder(root, RULE), "fills.jsonl", event)
    return event


def value(held: Holdings, prices: dict[str, float]) -> float:
    """Cash plus the coins at `prices`."""
    return held.cash + sum(q * prices[p] for p, q in held.qty.items())


def daily_closes(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Close by UTC day (rows) and product (columns) from the stored daily candles."""
    series = {
        product: frame.assign(day=pd.to_datetime(frame["event_time"], utc=True).dt.normalize())
        .drop_duplicates("day")
        .set_index("day")["close"]
        for product, frame in frames.items()
    }
    return pd.DataFrame(series).sort_index()


def equity_path(events: list[dict], closes: pd.DataFrame) -> pd.Series:
    """End-of-day equity by UTC day from the first event: holdings at each day's end, valued at its close."""
    if not events:
        return pd.Series(dtype=float)
    first = pd.Timestamp(events[0]["time"]).tz_convert("UTC").normalize()
    days = closes.loc[closes.index >= first]
    return pd.Series(
        [value(holdings(events, day + timedelta(days=1)), closes.loc[day].to_dict()) for day in days.index],
        index=days.index,
    )


def status_of(
    events: list[dict], closes: pd.DataFrame, prices: dict[str, float], today: pd.Timestamp
) -> Status:
    """Equity now, net deposits, the peak (of end-of-day marks and now) and the previous day's end equity."""
    held = holdings(events)
    path = equity_path(events, closes)
    equity = value(held, prices)
    yesterday = path[path.index < today]
    day_start = float(yesterday.iloc[-1]) if len(yesterday) else equity
    resets = [pd.Timestamp(e["time"]).tz_convert("UTC").normalize() for e in events if e["kind"] == "reset"]
    since_reset = path[path.index >= max(resets)] if resets else path
    peak = max([equity, *since_reset.tolist()])
    return Status(equity, held.deposited, peak, day_start, held, prices)


def drawdown(status: Status) -> float:
    """How far equity is below its peak, as a fraction of the peak."""
    return 1.0 - status.equity / status.peak if status.peak > 0 else 0.0


def day_return(status: Status) -> float:
    """Equity now against the previous day's end, as a fraction of it."""
    return status.equity / status.day_start - 1.0 if status.day_start > 0 else 0.0


def model_returns(decisions: list[dict], closes: pd.DataFrame) -> pd.Series:
    """The unscaled crypto book's daily return: the book decided on day D earns D's close-to-close move."""
    rows = {}
    for decision in decisions:
        day = pd.Timestamp(decision["date"], tz="UTC")
        exposure = crypto_book(decision)
        if day in closes.index and (day - timedelta(days=1)) in closes.index:
            move = closes.loc[day] / closes.loc[day - timedelta(days=1)] - 1.0
            rows[day] = sum(exposure.get(p, 0.0) * float(move[p]) for p in PRODUCTS)
    return pd.Series(
        list(rows.values()), index=pd.DatetimeIndex(list(rows), tz="UTC"), dtype=float
    ).sort_index()


def crypto_book(decision: dict, scaled: bool = True) -> dict[str, float]:
    """The crypto rows of a swarm decision as fractions of equity: the members' average, times the scale."""
    if decision.get("guard") == "fired":
        return {}
    book: dict[str, float] = {}
    members = decision["members"]
    for exposures in members.values():
        for product, exposure in exposures.items():
            if product in PRODUCTS:
                book[product] = book.get(product, 0.0) + exposure / len(members)
    return {p: v * (decision["scale"] if scaled else 1.0) for p, v in book.items()}


def tracking_gap(events: list[dict], closes: pd.DataFrame, decisions: list[dict]) -> float | None:
    """Pilot return minus the model's over the last `TRACKING_DAYS` days; None if nothing is comparable."""
    path = equity_path(events, closes)
    if len(path) < 2:
        return None
    window = path.iloc[-(TRACKING_DAYS + 1) :]
    start, end = window.index[0], window.index[-1]
    if any(
        start <= pd.Timestamp(e["time"]).tz_convert("UTC") < end + timedelta(days=1)
        and e["kind"] in CASH_KINDS
        for e in events[1:]
    ):
        return None  # cash moved inside the window: the plain return is not comparable
    model = model_returns(decisions, closes)
    model = model[(model.index > start) & (model.index <= end)]
    if model.empty:
        return None
    return float(window.iloc[-1] / window.iloc[0] - 1.0 - ((1.0 + model).prod() - 1.0))


def load_guard(path: Path):
    """The `check` function of the promoted order guard."""
    if not path.exists():
        raise LabError(f"order guard not found at {path}: do not trade without the pre-trade check")
    spec = importlib.util.spec_from_file_location("pilot_order_guard", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.check


def guard_state(status: Status) -> dict:
    """The account in the guard's terms: the initial balance is the peak, so the floor sits 20% below it."""
    return {
        "initial_balance": status.peak,
        "day_start_equity": status.day_start,
        "equity": status.equity,
        "high_water": status.peak,
        "positions": {p: q * status.prices[p] for p, q in status.holdings.qty.items()},
        "halted": drawdown(status) >= STOP_DRAWDOWN or day_return(status) <= -DAILY_LOSS,
    }


class Order(NamedTuple):
    """One line of the order sheet."""

    product: str
    side: str
    notional: float
    qty: float
    price: float
    allowed: bool
    reason: str


def order_sheet(status: Status, book: dict[str, float], check) -> list[Order]:
    """Orders that move the holdings to the book (not inside the band), each run through the guard."""
    orders = []
    for product in PRODUCTS:
        price, target = status.prices[product], book.get(product, 0.0) * status.equity
        current = status.holdings.qty[product] * price
        diff = target - current
        flat = target <= 0.0
        if abs(diff) < MIN_ORDER or (abs(diff) < BAND * status.equity and not flat):
            continue
        side, notional = ("buy", diff) if diff > 0 else ("sell", min(-diff, current))
        got = check(RULES, guard_state(status), {"symbol": product, "side": side, "notional": notional})
        orders.append(Order(product, side, notional, notional / price, price, got["allowed"], got["reason"]))
    return sorted(orders, key=lambda o: o.side != "sell")  # sells first: they free cash for the buys


def orders_text(status: Status, orders: list[Order], decision: dict, today: str) -> str:
    """The order sheet as markdown."""
    stale = (
        ""
        if decision["date"] == today
        else f"\n**The newest swarm decision is dated {decision['date']}, not {today}.**\n"
    )
    rows = [
        [
            o.product,
            o.side,
            f"{o.notional:,.2f}",
            f"{o.qty:.8f}",
            f"{o.price:,.2f}",
            "yes" if o.allowed else f"NO: {o.reason}",
        ]
        for o in orders
    ]
    table = (
        markdown_table(["product", "side", "USD", "quantity", "price", "allowed"], rows)
        if rows
        else "No orders: the pilot is inside the band."
    )
    return "\n".join(
        [
            "# Pilot order sheet",
            stale,
            f"Equity {status.equity:,.2f} (cash {status.holdings.cash:,.2f}); decision {decision['date']}"
            f"{', guard fired: flat' if decision.get('guard') == 'fired' else ''}.",
            "",
            table,
            "",
            "Place each order by hand, then record it with `lab paper fill`.",
        ]
    )


class Alert(NamedTuple):
    """A tripped stop rule: `stop` ones mean go flat; `review` ones mean look."""

    level: str
    rule: str
    message: str


def alerts_of(status: Status, gap: float | None, extras: tuple[bool, bool]) -> list[Alert]:
    """The stop rules of the plan that can be computed. `extras` is (data stale, orders pending too long)."""
    out = []
    if day_return(status) <= -DAILY_LOSS:
        out.append(
            Alert("stop", "daily loss", f"{day_return(status):+.2%} today: flat for the rest of the UTC day")
        )
    if drawdown(status) >= STOP_DRAWDOWN:
        out.append(
            Alert(
                "stop",
                "drawdown",
                f"{drawdown(status):.1%} below the peak: flat and stop until the owner decides",
            )
        )
    elif drawdown(status) >= REVIEW_DRAWDOWN:
        out.append(Alert("review", "drawdown", f"{drawdown(status):.1%} below the peak: review"))
    if gap is not None and abs(gap) > TRACKING_LIMIT:
        out.append(
            Alert(
                "stop",
                "tracking",
                f"{gap:+.2%} against the model over {TRACKING_DAYS} days (limit {TRACKING_LIMIT:.0%})",
            )
        )
    if extras[0]:
        out.append(Alert("stop", "data", "no closed daily bar by 02:00 UTC, or no swarm decision today"))
    if extras[1]:
        out.append(Alert("review", "idle", f"orders pending and no fill for {IDLE_DAYS} days"))
    return out


def data_is_stale(closes: pd.DataFrame, decisions: list[dict], now: datetime) -> bool:
    """After 02:00 UTC the newest closed bar must be yesterday's and the swarm must have decided today."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    if pd.Timestamp(now).tz_convert("UTC").hour < 2:
        return False
    newest = closes.index.max() if len(closes) else None
    decided = decisions[-1]["date"] if decisions else None
    return newest is None or newest < today - timedelta(days=1) or decided != f"{today:%Y-%m-%d}"


def idle_too_long(events: list[dict], orders: list[Order], now: datetime) -> bool:
    """Orders are waiting and the last fill is older than `IDLE_DAYS` days (or there is none)."""
    fills = [pd.Timestamp(e["time"]) for e in events if e["kind"] == "fill"]
    last = max(fills) if fills else pd.Timestamp(events[0]["time"]) if events else None
    return bool(orders) and (last is None or pd.Timestamp(now) - last > timedelta(days=IDLE_DAYS))


def realised_cost_bps(events: list[dict]) -> float | None:
    """Mean cost per fill in bps (fee plus the move against the reference price), over fills that have one."""
    costs = []
    for e in events:
        if e["kind"] != "fill" or not e.get("ref"):
            continue
        sign = 1.0 if e["side"] == "buy" else -1.0
        slip = sign * (e["price"] - e["ref"]) / e["ref"]
        costs.append(1e4 * (slip + e["fee"] / (e["qty"] * e["price"])))
    return sum(costs) / len(costs) if costs else None


def pilot_text(status: Status, events: list[dict], gap: float | None) -> str:
    """The pilot report: equity, profit, drawdown, tracking against the model and realised cost."""
    cost = realised_cost_bps(events)
    fills = sum(1 for e in events if e["kind"] == "fill")
    rows = [
        ["equity (USD)", status.equity],
        ["net deposits (USD)", status.deposited],
        ["profit (USD)", status.equity - status.deposited],
        ["cash (USD)", status.holdings.cash],
        ["below the peak", drawdown(status)],
        ["return today", day_return(status)],
        ["fills", fills],
        ["tracking gap to the model (28 days)", "n/a" if gap is None else gap],
        ["mean realised cost per fill (bps)", "n/a" if cost is None else cost],
    ]
    held = markdown_table(
        ["product", "quantity", "USD"], [[p, q, q * status.prices[p]] for p, q in status.holdings.qty.items()]
    )
    return "\n\n".join(["# Pilot account", markdown_table(["measure", "value"], rows), "## Holdings", held])


def book_for(root: Path, scaled: bool = True) -> tuple[dict[str, float], dict]:
    """The latest swarm decision's crypto book (scaled unless asked not to be), and the decision."""
    decisions = read_log(folder(root, "swarm"), "decisions.jsonl")
    if not decisions:
        raise LabError("no swarm decision yet: run `lab paper run --account all` first")
    return crypto_book(decisions[-1], scaled), decisions[-1]
