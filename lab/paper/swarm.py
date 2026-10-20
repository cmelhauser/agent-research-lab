"""The swarm: an ensemble paper account that votes the other paper accounts into one target book.

No orders and no keys. Each day it reads the latest decision of every enabled member (the incumbent, the
shadow, dollar-weak and the ETF account), gives each an equal vote, and adds their exposures into one target
book as fractions of the swarm's equity. Its own simulated equity follows the members' logged returns
(rebalancing between members assumed free) scaled by a prop-style floor-aware sizer: the scale falls as
equity nears a 10% static floor and when recent volatility is high against a 5% daily cap, using the same
function as the challenge simulator. The daily guard needs intraday data, so it is only evaluated at the day's
close here (a cap breach is flagged, not prevented); intraday protection stays in the simulator until an
execution layer exists. Members that are not ready are listed with the reason and carry no vote: `sol-trend`
waits for its one-shot holdout and a paper account of its own, and the XRP agents never earned a place.
Logs append under `paper/swarm/`; running every hour is safe because only new days are processed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from lab.paper.challenge import ACCOUNTS
from lab.paper.runner import START_EQUITY, append, folder, read_log, save_state
from lab.research.prop import RuleSet, realised_sigma, sizer_scale
from lab.research.report import markdown_table

RULE = "swarm"
MEMBERS = {account: rule for account, rule in ACCOUNTS.items() if account != "swarm"}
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
    if mine[-1].get("confirmed"):
        return "holdout confirmed, but it has no paper account of its own yet"
    return "failed its holdout"


def member_exposures(account: str, row: dict) -> dict[str, float]:
    """One member's exposure per instrument as a fraction of that member's own equity."""
    if account == "incumbent":
        return {"BTC-USD": float(row["target"])}
    if account == "etf":
        return {t: float(w) for t, w in row["weights"].items() if t != "BIL"}
    return {p: 0.5 * float(t) for p, t in row["targets"].items()}


def member_equity(root: Path) -> pd.DataFrame:
    """Each member's logged equity by date (forward filled across days it did not log)."""
    series = {}
    for account, rule in MEMBERS.items():
        rows = read_log(folder(root, rule), "equity.jsonl")
        if rows:
            series[account] = pd.Series(
                [float(r["equity"]) for r in rows], index=pd.to_datetime([r["date"] for r in rows])
            )
    return pd.DataFrame(series).sort_index().ffill()


def replay(returns: pd.DataFrame, start_equity: float = START_EQUITY) -> list[dict]:
    """The swarm's daily rows from the members' daily returns: equal votes, then the floor-aware scale.

    The scale for each day is decided from equity and volatility known before that day.
    """
    votes = returns.mean(axis=1).to_numpy()
    sigma = realised_sigma(votes)
    equity, rows = start_equity, []
    for i, (day, blended) in enumerate(zip(returns.index, votes, strict=True)):
        scale = float(
            sizer_scale(np.array([equity / start_equity]), np.array([0.9]), np.array([sigma[i]]), SPEC)[0]
        )
        gain = scale * float(blended)
        equity *= 1.0 + gain
        rows.append(
            {
                "date": f"{day:%Y-%m-%d}",
                "equity": equity,
                "blended_return": float(blended),
                "scale": scale,
                "return": gain,
                "cap_breach": gain <= -SPEC.cap,
                "floor_distance": equity / start_equity - 0.9,
            }
        )
    return rows


def target_book(root: Path, scale: float) -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    """The target exposure per instrument (equal votes times the scale) and each member's exposures."""
    members = {
        account: member_exposures(account, read_log(folder(root, rule), "equity.jsonl")[-1])
        for account, rule in MEMBERS.items()  # every member has rows: `run_swarm` waits otherwise
    }
    book: dict[str, float] = {}
    for exposures in members.values():
        for instrument, exposure in exposures.items():
            book[instrument] = book.get(instrument, 0.0) + scale * exposure / len(members)
    return book, members


def run_swarm(root: Path) -> tuple[str, dict | None]:
    """Process every day the members have logged since the last run; returns (status, latest row)."""
    equity = member_equity(root)
    if len(equity.columns) < len(MEMBERS) or len(equity) < 2:
        return "waiting for every member to log two days", None
    path = folder(root, RULE)
    done = {r["date"] for r in read_log(path, "equity.jsonl")}
    returns = equity.pct_change().dropna()
    first = f"{returns.index[0]:%Y-%m-%d}"
    rows = replay(returns)
    new = [r for r in rows if r["date"] not in done]
    if not new:
        return "already decided", None
    for row in new:
        append(path, "equity.jsonl", row)
    book, members = target_book(root, new[-1]["scale"])
    decision = {
        "date": new[-1]["date"],
        "book": book,
        "members": members,
        "not_ready": {"sol-trend": sol_status(root), **NOT_READY},
        "scale": new[-1]["scale"],
    }
    append(path, "decisions.jsonl", decision)
    save_state(path, State(first, START_EQUITY, new[-1]["date"]))
    return "decided", {**new[-1], **decision}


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
