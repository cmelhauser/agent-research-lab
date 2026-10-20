"""Mock evaluations: each paper account's logged equity run through the prop-firm decision sub-family.

Milestone P5 of docs/PLAN-prop.md. The accounts trade their rules unchanged (no sizer or guard, full size),
so this is a view of what the live paper path would have done under each no-clock, static-floor rule shape
from the account's first logged day: passed, failed (which rule) or still open, with the worst day against
the daily caps and the distance to the floors. No trades, no trials; it only reads the equity logs.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.paper.runner import folder, read_log
from lab.research.prop import Paths, RuleSet, decision_family, run_evaluation
from lab.research.report import markdown_table

ACCOUNTS = {
    "incumbent": "sma100+voltarget",
    "shadow": "btc+eth-ensemble",
    "dollar": "dollar-weak",
    "etf": "diversifier-etf",
    "sol": "sol-trend",
    "swarm": "swarm",
}
MIN_DAYS = 2


class CellStatus(NamedTuple):
    """One rule shape's outcome on the logged path."""

    rules: RuleSet
    outcome: str  # passed, failed or open
    days: int


class AccountView(NamedTuple):
    """Everything the view reports for one account."""

    name: str
    days: int
    equity_change: float
    worst_day: float
    qualifying_days: int
    drawdown: float
    cells: list[CellStatus]


def logged_returns(path: Path) -> pd.Series:
    """Daily returns from an account's append-only equity log (one row per decision day)."""
    rows = read_log(path, "equity.jsonl")
    if len(rows) < MIN_DAYS:
        return pd.Series(dtype=float)
    equity = pd.Series([float(r["equity"]) for r in rows], index=pd.to_datetime([r["date"] for r in rows]))
    return equity.pct_change().dropna()


def evaluate(returns: pd.Series, family: list[RuleSet] | None = None) -> list[CellStatus]:
    """Every rule shape from the first logged day (daily closes only: the logs have no intraday points)."""
    paths = Paths.from_daily(returns.to_numpy(float))
    out = []
    for rules in family if family is not None else decision_family():
        result = run_evaluation(paths, rules, np.array([0]))
        outcome = {1: "passed", 0: "failed", -1: "open"}[int(result.result[0])]
        out.append(CellStatus(rules, outcome, int(result.days[0])))
    return out


def view(name: str, returns: pd.Series) -> AccountView:
    """The summary figures and every cell's status."""
    equity = (1.0 + returns).cumprod()
    drawdown = float(1.0 - equity.iloc[-1] / max(1.0, equity.max())) if len(equity) else 0.0
    return AccountView(
        name,
        len(returns),
        float(equity.iloc[-1] - 1.0) if len(equity) else 0.0,
        float(returns.min()) if len(returns) else 0.0,
        int((returns >= 0.008).sum()),
        drawdown,
        evaluate(returns) if len(returns) else [],
    )


def failed_reasons(cells: list[CellStatus]) -> str:
    """Which rule features the failed cells share, in words."""
    failed = [c for c in cells if c.outcome == "failed"]
    if not failed:
        return "none"
    caps = sorted({c.rules.cap for c in failed})
    floors = sorted({c.rules.floor for c in failed})
    return f"caps {', '.join(f'{c:.0%}' for c in caps)}; floors {', '.join(f'{f:.0%}' for f in floors)}"


def account_text(account: AccountView) -> str:
    """One account's section."""
    if account.days < 1:
        return f"## {account.name}\n\nNot enough days logged yet."
    counts = {k: sum(c.outcome == k for c in account.cells) for k in ("passed", "failed", "open")}
    tally = " / ".join(str(counts[k]) for k in ("passed", "failed", "open"))
    table = markdown_table(
        ["measure", "value"],
        [
            ["days logged", account.days],
            ["equity change since start", account.equity_change],
            ["drawdown from the peak", account.drawdown],
            ["worst day", account.worst_day],
            ["qualifying days (at least +0.8%)", account.qualifying_days],
            ["cells passed / failed / open (of 32)", tally],
            ["failed cells share", failed_reasons(account.cells)],
        ],
    )
    return f"## {account.name}\n\n{table}"


def challenge_report(root: Path, accounts: list[str]) -> str:
    """The mock-evaluation view for the chosen accounts."""
    sections = [
        "# Mock evaluations: the paper accounts under the decision sub-family",
        "Each account's logged equity (full size, no sizer or guard) from its first logged day through the "
        "32 no-clock, static-floor rule shapes (`docs/research/preregistration-prop-simulator.md`). Daily "
        "closes only, so intraday cap breaches are not seen. Evidence needs at least four weeks; a "
        "cell that is "
        "'open' has neither reached its target nor broken a rule.",
    ]
    for key in accounts:
        rule = ACCOUNTS[key]
        sections.append(account_text(view(rule, logged_returns(folder(root, rule)))))
    return "\n\n".join(sections)
