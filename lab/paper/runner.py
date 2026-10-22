"""Paper trading: run one pre-selected rule against live Coinbase prices, with a simulated broker.

Once per UTC day, after the previous day's candle has closed, the runner refreshes the daily bars,
computes the rule's target exposure from closed bars only, trades the simulated account to it at the
live price, and appends the result to an append-only log under `paper/<rule>/`. Running it more often
is safe: it acts at most once a day and otherwise reports why it did nothing. No orders are sent.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.data.coinbase import CANDLE_KEY, EXCHANGE_API, CandleRequest, spot_candles
from lab.data.http import HttpClient
from lab.data.store import EVENT_TIME, Store
from lab.errors import DataError
from lab.paper.broker import Account, Fill, rebalance
from lab.research.classical import CANDIDATE, DAILY, rules

PRODUCT = "BTC-USD"
START_EQUITY = 10_000.0
REFRESH_DAYS = 10
PAPER = Path("paper")


@dataclass
class State:
    """The persistent paper account."""

    rule: str
    start_date: str
    start_equity: float
    cash: float
    btc: float
    last_decision: str | None = None

    def account(self) -> Account:
        """The broker account described by this state."""
        return Account(self.cash, self.btc)


class Result(NamedTuple):
    """What one run did."""

    status: str
    target: float | None
    price: float | None
    equity: float | None
    fill: Fill | None


def folder(root: Path, rule: str = CANDIDATE) -> Path:
    """Where this rule's paper-trading files live."""
    return root / PAPER / rule.replace("+", "-")


def load_state(path: Path) -> State | None:
    """The saved state, or None before the first run."""
    file = path / "state.json"
    return State(**json.loads(file.read_text(encoding="utf-8"))) if file.exists() else None


def save_state(path: Path, state: State) -> None:
    """Write the state atomically."""
    path.mkdir(parents=True, exist_ok=True)
    tmp = path / "state.json.tmp"
    tmp.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")
    tmp.replace(path / "state.json")


def append_dated(path: Path, name: str, row: dict) -> bool:
    """Append a row unless the log has one for that date (a retry after a crash must not add a second)."""
    if any(r.get("date") == row["date"] for r in read_log(path, name)):
        return False
    append(path, name, row)
    return True


def append(path: Path, name: str, row: dict) -> None:
    """Append one JSON line to a log file."""
    path.mkdir(parents=True, exist_ok=True)
    with (path / name).open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


def read_log(path: Path, name: str) -> list[dict]:
    """All rows of a log file; a torn last line (a crash mid-append) is ignored, any other bad line is not."""
    file = path / name
    if not file.exists():
        return []
    lines = [line for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = []
    for i, line in enumerate(lines):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            if i < len(lines) - 1:
                raise DataError(f"{file}: line {i + 1} is not valid JSON") from e
    return rows


def refresh_daily(
    store: Store, client: HttpClient, now: datetime, product: str = PRODUCT, dataset: str = DAILY
) -> pd.DataFrame:
    """Fetch the latest closed daily candles into the store and return the whole history."""
    end = pd.Timestamp(now).tz_convert("UTC").normalize()
    start = end - timedelta(days=REFRESH_DAYS)
    try:
        newest = store.read(dataset)[EVENT_TIME].max()
    except DataError:  # nothing stored yet
        newest = None
    if newest is not None and newest - timedelta(days=1) < start:
        start = newest - timedelta(days=1)  # after a long downtime, fetch from the last stored bar: no hole
    fresh = spot_candles(
        client, CandleRequest(product, 86400, start.to_pydatetime(), end.to_pydatetime()), now
    )
    if not fresh.empty:
        store.write(dataset, fresh, CANDLE_KEY)
    return store.read(dataset)


def live_price(client: HttpClient, product: str = PRODUCT) -> float:
    """The latest traded price of `product` from Coinbase's public ticker."""
    body = client.get_json(f"{EXCHANGE_API}/products/{product}/ticker")
    try:
        price = float(body["price"])
    except (KeyError, TypeError, ValueError) as e:
        raise DataError(f"coinbase ticker: unexpected response {str(body)[:200]}") from e
    if price <= 0:
        raise DataError("coinbase ticker: non-positive price")
    return price


def run_once(
    root: Path, store: Store, client: HttpClient, now: datetime, costs: tuple[float, float]
) -> Result:
    """Make today's paper-trading decision if it hasn't been made yet."""
    today = pd.Timestamp(now).tz_convert("UTC").normalize()
    path = folder(root)
    state = load_state(path) or State(CANDIDATE, f"{today:%Y-%m-%d}", START_EQUITY, START_EQUITY, 0.0)
    if state.last_decision == f"{today:%Y-%m-%d}":
        return Result("already decided today", None, None, None, None)
    frame = refresh_daily(store, client, now)
    frame = frame[frame[EVENT_TIME] < today].sort_values(EVENT_TIME).reset_index(drop=True)
    if frame.empty or frame[EVENT_TIME].iloc[-1] != today - timedelta(days=1):
        return Result("yesterday's candle is not available yet", None, None, None, None)
    target = float(rules(frame["close"])[CANDIDATE].iloc[-1])
    price = live_price(client)
    account = state.account()
    fill = rebalance(account, min(max(target, 0.0), 1.0), price, *costs)
    state.cash, state.btc, state.last_decision = account.cash, account.btc, f"{today:%Y-%m-%d}"
    if fill:
        append(path, "trades.jsonl", {"date": state.last_decision, **fill._asdict()})
    row = {
        "date": state.last_decision,
        "price": price,
        "target": target,
        "btc": account.btc,
        "cash": account.cash,
        "equity": account.equity(price),
    }
    append_dated(path, "equity.jsonl", row)
    save_state(path, state)
    return Result("decided", target, price, row["equity"], fill)
