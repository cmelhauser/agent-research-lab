"""The swarm: an ensemble paper account that votes the other paper accounts into one target book.

No orders and no keys. Each day it reads the latest decision of every enabled member (the incumbent, the
shadow, dollar-weak and the ETF account), gives each an equal vote, and adds their exposures into one target
book as fractions of the swarm's equity. Its own simulated equity follows the members' logged returns
(rebalancing between members assumed free) scaled by a prop-style floor-aware sizer: the scale falls as
equity nears a 10% static floor and when recent volatility is high against a 5% daily cap, using the same
function as the challenge simulator. The daily guard needs intraday data, so it is only evaluated at the day's
close here (a cap breach is flagged, not prevented); intraday protection stays in the simulator until an
execution layer exists. Members that are not ready are listed with the reason and carry no vote: `sol-trend`
was confirmed alone by its holdout but failed the ensemble check (it runs as its own observation account),
and the XRP agents never earned a place.

The intraday guard runs with every hourly call: it values the day's book at the live tickers against the
previous close and, when the estimated loss reaches 60% of the 5% daily cap, flattens the book for the rest
of the UTC day (logged in `guard.jsonl`). The flatten and the re-entry are charged at 10 bps per side on the
crypto legs; ETF legs are assumed not to move intraday. Logs append under `paper/swarm/`; running every hour
is safe because only new days are processed. If the member list ever changes, archive `paper/swarm/` first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import EVENT_TIME, Store
from lab.paper import sol
from lab.paper.runner import START_EQUITY, append, folder, live_price, read_log, refresh_daily, save_state
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY
from lab.research.prop import RuleSet, realised_sigma, sizer_scale
from lab.research.report import markdown_table

RULE = "swarm"
MEMBERS = {
    "incumbent": "sma100-voltarget",
    "shadow": "btc-eth-ensemble",
    "dollar": "dollar-weak",
    "etf": "diversifier-etf",
}
GUARD_FRACTION, GUARD_COST = 0.6, 0.001  # of the daily cap; 10 bps per side
PRODUCTS = {"BTC-USD": DAILY, "ETH-USD": ETH_DAILY, "SOL-USD": sol.DATASET}
SPEC = RuleSet((0.10,), 0.05, 0.10, False, (0, 0.0), None, None)  # one phase, 5% daily cap, 10% static floor
HOLDOUT_RECORDS = Path("docs/research/holdout-records.jsonl")
NOT_READY = {
    "xrp-trend": "never earned a place: failed the entry rule in the third batch and the altcoin study",
    "xrp-sol-trend": "did not join in the altcoin study (Deflated Sharpe 0.63 at 69 trials)",
}


@dataclass
class State:
    """What the swarm has done so far."""

    start_date: str
    start_equity: float
    last_date: str


def sol_status(root: Path) -> str:
    """Why `sol-trend` has no vote yet, from the spent-holdout records."""
    file = root / HOLDOUT_RECORDS
    rows = (
        [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []
    )
    mine = [r for r in rows if r.get("candidate") == "sol-trend"]
    if not mine:
        return "waiting for its one-shot holdout (not yet spent)"
    if mine[-1].get("confirmed") and mine[-1].get("ensemble_passes"):
        return "holdout and ensemble check passed; a vote needs a pre-registered change"
    if mine[-1].get("confirmed"):
        return "confirmed alone, but the ensemble check failed: observed in its own paper account, no vote"
    return "failed its holdout"


def member_exposures(account: str, row: dict) -> dict[str, float]:
    """One member's exposure per instrument as a fraction of that member's own equity."""
    if account == "incumbent":
        return {"BTC-USD": float(row["target"])}
    if account == "etf":
        return {t: float(w) for t, w in row["weights"].items() if t != "BIL"}
    return {p: 0.5 * float(t) for p, t in row["targets"].items()}


CRYPTO_MEMBERS = (
    "incumbent",
    "shadow",
    "dollar",
)  # these log every UTC day; the ETF account only on trading days
ETF_LAG_DAYS = 4  # a long weekend: the ETF account's last row may be this many days behind


def member_dates(root: Path) -> dict[str, pd.Timestamp]:
    """The date of each member's newest logged row."""
    out = {}
    for account, rule in MEMBERS.items():
        rows = read_log(folder(root, rule), "equity.jsonl")
        if rows:
            out[account] = pd.Timestamp(rows[-1]["date"])
    return out


def ready_date(root: Path) -> pd.Timestamp | None:
    """The newest date every member has logged (the ETF account allowed to lag over a weekend), or None.

    A day is decided only when all of its members have logged it: a lagging member would otherwise be
    forward-filled with a zero return and the day's row frozen with that placeholder.
    """
    dates = member_dates(root)
    if any(a not in dates for a in MEMBERS):
        return None
    cutoff = min(dates[a] for a in CRYPTO_MEMBERS)
    return cutoff if dates["etf"] >= cutoff - pd.Timedelta(days=ETF_LAG_DAYS) else None


def member_equity(root: Path) -> pd.DataFrame:
    """Each member's logged equity by date (forward filled across days it did not log)."""
    series = {}
    for account, rule in MEMBERS.items():  # every member has rows: `run_swarm` waits otherwise
        rows = read_log(folder(root, rule), "equity.jsonl")
        series[account] = pd.Series(
            [float(r["equity"]) for r in rows], index=pd.to_datetime([r["date"] for r in rows])
        )
    return pd.DataFrame(series).sort_index().ffill()


def replay(
    returns: pd.DataFrame, start_equity: float = START_EQUITY, guards: dict[str, dict] | None = None
) -> list[dict]:
    """The swarm's daily rows from the members' daily returns: equal votes, then the floor-aware scale.

    The scale for each day is decided from equity and volatility known before that day. A row's return
    is the previous day's performance, so a guard that fired on day D replaces the row dated D + 1 with
    its realised loss less the re-entry cost.
    """
    guards = guards or {}
    votes = returns.mean(axis=1).to_numpy()
    sigma = realised_sigma(votes)
    equity, rows = start_equity, []
    for i, (day, blended) in enumerate(zip(returns.index, votes, strict=True)):
        scale = float(
            sizer_scale(np.array([equity / start_equity]), np.array([0.9]), np.array([sigma[i]]), SPEC)[0]
        )
        gain = scale * float(blended)
        held_day = returns.index[i - 1] if i else day - timedelta(days=1)  # the day that was actually held
        fired = guards.get(f"{held_day:%Y-%m-%d}")
        if fired:
            gain = fired["realised"] - fired["cost"]
        equity *= 1.0 + gain
        rows.append(
            {
                "date": f"{day:%Y-%m-%d}",
                "equity": equity,
                "blended_return": float(blended),
                "scale": scale,
                "return": gain,
                "cap_breach": gain <= -SPEC.cap,
                "guard": bool(fired),
                "floor_distance": equity / start_equity - 0.9,
            }
        )
    return rows


def next_scale(returns: pd.DataFrame, equity: float, start_equity: float = START_EQUITY) -> float:
    """The sizer's scale for the day that has not been realised yet.

    A row's own scale sizes the day just finished. The book published now sizes the next day, so it needs the
    equity after the last row and the volatility including the last vote.
    """
    votes = np.append(returns.mean(axis=1).to_numpy(), 0.0)
    sigma = realised_sigma(votes)[-1]
    return float(sizer_scale(np.array([equity / start_equity]), np.array([0.9]), np.array([sigma]), SPEC)[0])


def target_book(root: Path, scale: float, upto: str) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """The target exposure per instrument (equal votes times the scale) and each member's exposures."""
    members = {
        account: member_exposures(
            account, [r for r in read_log(folder(root, rule), "equity.jsonl") if r["date"] <= upto][-1]
        )
        for account, rule in MEMBERS.items()  # every member has a row up to `upto`: the run waits otherwise
    }
    book: dict[str, float] = {}
    for exposures in members.values():
        for instrument, exposure in exposures.items():
            book[instrument] = book.get(instrument, 0.0) + scale * exposure / len(members)
    return book, members


def run_swarm(root: Path) -> tuple[str, dict | None]:
    """Process every day all members have logged since the last run; returns (status, latest row)."""
    cutoff = ready_date(root)
    if cutoff is None:
        return "waiting for every member to log", None
    equity = member_equity(root)
    equity = equity[equity.index <= cutoff]
    if len(equity) < 2:
        return "waiting for every member to log two days", None
    path = folder(root, RULE)
    done = {r["date"] for r in read_log(path, "equity.jsonl")}
    returns = equity.pct_change().dropna()
    first = f"{returns.index[0]:%Y-%m-%d}"
    guards = {r["date"]: r for r in read_log(path, "guard.jsonl")}
    rows = replay(returns, guards=guards)
    new = [r for r in rows if r["date"] not in done]
    if not new:
        return "already decided", None
    for row in new:
        append(path, "equity.jsonl", row)
    scale = next_scale(returns, new[-1]["equity"])
    book, members = target_book(root, scale, new[-1]["date"])
    decision = {
        "date": new[-1]["date"],
        "book": book,
        "members": members,
        "not_ready": {"sol-trend": sol_status(root), **NOT_READY},
        "scale": scale,
    }
    append(path, "decisions.jsonl", decision)
    save_state(path, State(first, START_EQUITY, new[-1]["date"]))
    return "decided", {**new[-1], **decision}


def guard_check(root: Path, store: Store, client: HttpClient, now: datetime) -> str:
    """Value today's book at live prices; flatten it for the rest of the UTC day on a 3% estimated loss."""
    path, today = folder(root, RULE), f"{pd.Timestamp(now).tz_convert('UTC'):%Y-%m-%d}"
    decisions = read_log(path, "decisions.jsonl")
    if not decisions or decisions[-1]["date"] != today:
        return "no decision for today to guard"
    if any(r["date"] == today for r in read_log(path, "guard.jsonl")):
        return "guard already fired today: the book stays flat until tomorrow"
    book = decisions[-1]["book"]
    loss, crypto = 0.0, 0.0
    for product, dataset in PRODUCTS.items():
        if product not in book:
            continue
        frame = refresh_daily(store, client, now, product, dataset)
        closed = frame[frame[EVENT_TIME] < pd.Timestamp(today, tz="UTC")].sort_values(EVENT_TIME)
        loss += book[product] * (live_price(client, product) / float(closed["close"].iloc[-1]) - 1.0)
        crypto += abs(book[product])
    if loss > -GUARD_FRACTION * SPEC.cap:
        return f"guard ok: estimated move {loss:+.2%} of equity"
    cost = 2 * crypto * GUARD_COST  # the flatten and the re-entry, one side each
    append(path, "guard.jsonl", {"date": today, "estimated": loss, "realised": loss, "cost": cost})
    append(path, "decisions.jsonl", {**decisions[-1], "book": {}, "scale": 0.0, "guard": "fired"})
    return f"GUARD FIRED: estimated move {loss:+.2%} of equity; book flat until tomorrow"


def swarm_report(root: Path) -> str:
    """Equity, the latest book and the members that do not vote."""
    path = folder(root, RULE)
    rows, decisions = read_log(path, "equity.jsonl"), read_log(path, "decisions.jsonl")
    if len(rows) < 2 or not decisions:
        return f"# Paper trading: {RULE}\n\nNot enough days yet ({len(rows)} logged). Check back tomorrow."
    last, decision = rows[-1], decisions[-1]
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", len(rows)],
            ["equity (USD)", last["equity"]],
            ["return since start", last["equity"] / START_EQUITY - 1.0],
            ["latest scale", decision["scale"]],
            ["distance to the 10% floor (fraction of start)", last["floor_distance"]],
            ["days over the 5% daily cap", sum(1 for r in rows if r["cap_breach"])],
            ["days the intraday guard fired", sum(1 for r in rows if r.get("guard"))],
        ],
    )
    book = markdown_table(
        ["instrument", "target exposure"], [[k, v] for k, v in sorted(decision["book"].items())]
    )
    waiting = markdown_table(["member", "status"], [[k, v] for k, v in decision["not_ready"].items()])
    return "\n\n".join(
        [
            f"# Paper trading: {RULE}",
            f"Latest decision {decision['date']}. Equal votes from {len(decision['members'])} members.",
            table,
            "## Target book (fraction of swarm equity)",
            book,
            "## Members without a vote",
            waiting,
        ]
    )
