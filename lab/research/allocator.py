"""The firm allocator (milestone P4): each surveyed firm's rule shape, mapped to the nearest family cell,
scored for the chosen strategy with both P2 layers, and turned into a value per attempt at the pilot sizes.

Descriptive, no trials. The firm table is docs/research/prop-firms.yaml (research by hand, every item marked
verified or reported); the owner's limits are enforced here: never more than MAX_PER_FIRM at one firm, one
paid attempt at a time, pilot sizes of 25k and 50k. Nothing here pays a fee or opens an account.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import NamedTuple

import pandas as pd
import yaml

from lab.backtest.engine import Costs
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.research.classical import DAILY
from lab.research.diversifiers import CASH, RULES, load_prices
from lab.research.ensemble_two import FILTERS
from lab.research.hypothetical import CRYPTO, account_returns
from lab.research.portfolio import ETH_DAILY
from lab.research.prop import PICKED, START, Layers, Paths, RuleSet, held_weights, score_rules, strategy_paths
from lab.research.report import markdown_table

FIRMS_FILE = Path("docs/research/prop-firms.yaml")
MAX_PER_FIRM = 100_000  # the owner's hard cap on account size at any one firm
PILOT_SIZES = (25_000, 50_000)
STRATEGY = CRYPTO  # the crypto trio at its picked size, with both layers (docs/PLAN-prop.md, 6b)
COSTS = Costs(20.0, 10.0)  # 30 bps per side, the decision level
FUNDING_DRAG_YEARLY = 0.086  # what perpetual funding cost the long/flat candidate in 2020-24 (P3)
SPLIT_DEFAULT = 0.8
BOTH = Layers(True, True)


class Firm(NamedTuple):
    """One firm as recorded in the research table."""

    name: str
    fees: dict[int, float]
    phases: tuple[float, ...]
    daily_cap: float | None
    floor: float | None
    floor_model: str
    time_limit_days: int | None
    min_trading_days: int | None
    qualifying_day: float | None
    consistency_cap: float | None
    bots: str
    funding_charged: bool | str
    split: float
    verified: bool


def load_firms(path: Path) -> list[Firm]:
    """The firm table; unknown values stay None."""
    if not path.exists():
        raise LabError(f"{path} is missing; write the firm research first")
    rows = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    firms = []
    for row in rows:
        limit = row.get("time_limit_days")
        firms.append(
            Firm(
                str(row["name"]),
                {int(k): float(v) for k, v in (row.get("fees") or {}).items()},
                tuple(float(t) for t in (row.get("phases") or (0.10, 0.05))),
                row.get("daily_cap"),
                row.get("floor"),
                str(row.get("floor_model") or "unknown"),
                None if limit in (None, "unknown") else int(limit),
                row.get("min_trading_days"),
                row.get("qualifying_day"),
                row.get("consistency_cap"),
                str(row.get("bots") or "unknown"),
                row.get("funding_charged", "unknown"),
                float(row.get("split") or SPLIT_DEFAULT),
                bool(row.get("verified", False)),
            )
        )
    return firms


def nearest(value: float | None, choices: tuple[float, ...], default: float) -> float:
    """The family value closest to a firm's number (the family is the test harness, not the firm)."""
    if value is None:
        return default
    return min(choices, key=lambda c: abs(c - float(value)))


def to_cell(firm: Firm) -> RuleSet:
    """The family cell nearest to a firm's rule shape."""
    phases = (0.10,) if len(firm.phases) == 1 else (0.10, 0.05)
    qualifying = (5, 0.008) if (firm.min_trading_days or 0) > 0 or firm.qualifying_day else (0, 0.0)
    limit = None if firm.time_limit_days is None else int(nearest(firm.time_limit_days, (30, 60), 60))
    return RuleSet(
        phases,
        nearest(firm.daily_cap, (0.03, 0.05), 0.05),
        nearest(firm.floor, (0.06, 0.10), 0.10),
        firm.floor_model not in ("static", "unknown"),
        qualifying,
        limit,
        0.40 if firm.consistency_cap else None,
    )


def fits(firm: Firm) -> bool:
    """The owner's decision sub-family: no time limit and a static floor (unknown models do not fit)."""
    return firm.time_limit_days is None and firm.floor_model == "static"


class Attempt(NamedTuple):
    """One firm at one account size."""

    firm: str
    size: int
    fits: bool
    verified: bool
    bots: str
    fee: float | None
    p_pass: float
    median_days: float
    p_survive: float
    monthly_net: float
    value: float | None


def value_of(size: int, fee: float | None, outcome: tuple[float, float, float], split: float) -> float | None:
    """Rough value per attempt: pass chance x funded months (a year scaled by survival) x net monthly x
    split x size, minus the fee; None without a known fee. `outcome` is (p_pass, p_survive, net monthly)."""
    p_pass, p_survive, monthly = outcome
    if fee is None or math.isnan(p_pass) or math.isnan(monthly):
        return None
    months = 12.0 * (0.0 if math.isnan(p_survive) else p_survive)
    return p_pass * monthly * size * split * months - fee


def attempts(firm: Firm, paths: Paths) -> list[Attempt]:
    """The firm scored at each pilot size (sizes above the cap are never produced)."""
    score = score_rules(paths, to_cell(firm), BOTH)
    out = []
    for size in PILOT_SIZES:
        if size > MAX_PER_FIRM:
            raise LabError(f"{size} exceeds the owner's cap of {MAX_PER_FIRM} per firm")
        fee = firm.fees.get(size)
        if score is None:
            out.append(
                Attempt(firm.name, size, fits(firm), firm.verified, firm.bots, fee, *([math.nan] * 4), None)
            )
            continue
        # Unknown funding is charged: the conservative reading until the firm confirms in writing.
        drag = 0.0 if firm.funding_charged is False else FUNDING_DRAG_YEARLY / 12
        monthly = score.monthly - drag
        value = value_of(size, fee, (score.p_pass, score.p_survive, monthly), firm.split)
        out.append(
            Attempt(
                firm.name,
                size,
                fits(firm),
                firm.verified,
                firm.bots,
                fee,
                score.p_pass,
                score.median_days,
                score.p_survive,
                monthly,
                value,
            )
        )
    return out


def ranked(rows: list[Attempt]) -> list[Attempt]:
    """Firms that fit the sub-family, with verified rules and bots not forbidden, best value first."""
    eligible = [
        r
        for r in rows
        if r.fits and r.verified and r.bots in ("allowed", "restricted") and r.value is not None
    ]
    return sorted(eligible, key=lambda r: r.value, reverse=True)


def strategy_paths_for(store: Store) -> Paths:
    """The chosen strategy's paths at the decision cost level and its picked size."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    prices = {t: load_prices(store, t) for t in {t for rule in RULES.values() for t, _, _ in rule} | {CASH}}
    returns = account_returns(btc, eth, series, prices, COSTS)
    returns = returns[returns.index >= START]
    paths = strategy_paths(store, returns, held_weights(btc, eth, series, COSTS))
    return paths[STRATEGY].scaled(PICKED[STRATEGY])


def allocator_text(rows: list[Attempt], firms: list[Firm]) -> str:
    """The report."""
    best = ranked(rows)
    columns = [
        "firm",
        "size",
        "fits sub-family",
        "rules verified",
        "bots",
        "fee",
        "P(pass)",
        "median days",
        "P(survive 1y)",
        "net monthly (funding priced in)",
        "rough value per attempt",
    ]
    cells = markdown_table(
        ["firm", "nearest family cell", "fits", "verified"],
        [
            [
                f.name,
                to_cell(f).label + (f" limit {f.time_limit_days}d" if f.time_limit_days else " no limit"),
                fits(f),
                f.verified,
            ]
            for f in firms
        ],
    )
    plan = (
        f"**Recommended first attempt:** {best[0].firm} at {best[0].size:,} USD (fee {best[0].fee:,.0f})."
        if best
        else (
            "**No firm is eligible yet**: eligibility needs a verified no-clock, static-floor rule set with "
            "bots not forbidden."
        )
    )
    return "\n\n".join(
        [
            "# Firm allocator: the surveyed firms through the lab's rule family",
            "Generated by `lab research allocator`. Descriptive, no trials. Each firm's rule shape "
            "is mapped to "
            "the nearest family cell and the crypto trio at its picked size with both P2 layers is "
            "scored there "
            f"at 30 bps per side; perpetual funding is priced in at {FUNDING_DRAG_YEARLY:.1%} a year "
            "where a firm "
            f"charges it. Owner's limits: never above {MAX_PER_FIRM:,} USD at one firm, pilot sizes "
            f"{' and '.join(f'{s:,}' for s in PILOT_SIZES)}, one paid attempt at a time. Firm facts "
            "come from "
            "`docs/research/prop-firms.md` and must be verified in writing before any fee is paid.",
            plan,
            "## Firms and their nearest family cell",
            cells,
            "## Every firm at each pilot size",
            markdown_table(columns, [list(r) for r in rows]),
            "## Eligible firms, best value first (fits, verified, bots not forbidden)",
            markdown_table(columns, [list(r) for r in best]) if best else "none",
            "Value per attempt ignores firm execution and firm risk (payout denial, shutdown); it "
            "ranks firms, "
            "it does not forecast income. A second firm is considered only after the first attempt "
            "is funded or "
            "has failed.",
        ]
    )


def allocator_report(store: Store, _args: argparse.Namespace) -> str:
    """The allocator on the stored data and the firm table."""
    root = Path(store.root).parent if Path(store.root).name == "data" else Path.cwd()
    firms = load_firms(root / FIRMS_FILE if (root / FIRMS_FILE).exists() else FIRMS_FILE)
    paths = strategy_paths_for(store)
    rows = [row for firm in firms for row in attempts(firm, paths)]
    return allocator_text(rows, firms)
