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

import yaml

from lab.backtest.engine import Costs
from lab.data.store import Store
from lab.errors import LabError
from lab.research.hypothetical import CRYPTO
from lab.research.prop import PICKED, Layers, Paths, RuleSet, load_inputs, score_rules, strategy_paths
from lab.research.report import markdown_table

FIRMS_FILE = Path("docs/research/prop-firms.yaml")
MAX_PER_FIRM = 100_000  # the owner's hard cap on account size at any one firm
PILOT_SIZES = (25_000, 50_000)
STRATEGY = CRYPTO  # the crypto trio at its picked size, with both layers (docs/PLAN-prop.md, 6b)
COSTS = Costs(20.0, 10.0)  # 30 bps per side, the decision level
FUNDING_DRAG_YEARLY = (
    0.086  # Binance funding on the long side in 2020-24 (P3); the default when a firm's own is unknown
)
# Yearly cost of holding a long at the firm's own swap or funding terms, from docs/research/prop-firms.md,
# as a fraction of the notional held; None means the firm charges exchange funding (Binance assumed).
SWAP_YEARLY = {"Velotrade": 0.18, "Breakout": 0.12, "SizeProp": 0.18}
PAYOUT_CAPS = {"HyroTrader": 0.05}  # largest single payout as a fraction of the starting balance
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
    fee_refund: bool | None = None  # True when the fee is refunded with the first payout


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
                row.get("fee_refund"),
            )
        )
    return firms


def to_cell(firm: Firm) -> RuleSet:
    """The firm's own rule shape as a rule set: its targets, cap, floor, qualifying days, consistency and
    payout cap, with the family's defaults only where the matrix has no number."""
    qualifying = (
        (firm.min_trading_days or 5, firm.qualifying_day or 0.0)
        if (firm.min_trading_days or 0) > 0 or firm.qualifying_day
        else (0, 0.0)
    )
    return RuleSet(
        tuple(firm.phases),
        float(firm.daily_cap) if firm.daily_cap is not None else 0.05,
        float(firm.floor) if firm.floor is not None else 0.10,
        firm.floor_model not in ("static", "unknown"),
        qualifying,
        firm.time_limit_days,
        float(firm.consistency_cap) if firm.consistency_cap else None,
        PAYOUT_CAPS.get(firm.name),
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
    p_pass: float  # hourly-fill (pessimistic) bound
    stuck: float
    median_days: float
    p_survive: float
    income_net: float  # funded income per year as a fraction of the balance, funding priced in
    value: float | None
    p_pass_stop: float  # the optimistic bound (an ideal resting stop), informational
    p_pass_decided: float = math.nan  # passes among attempts that were decided (the no-clock outcome)
    refund: bool | None = None
    split: float = SPLIT_DEFAULT


def value_of(size: int, fee: float | None, p_pass: float, income: float, split: float) -> float | None:
    """Rough value per attempt: pass chance x mean payouts until a breach (survival is in it) x split x size,
    minus the fee; None without a known fee. Payouts cannot be negative, so the value is at least -fee."""
    if fee is None or math.isnan(p_pass) or math.isnan(income):
        return None
    return p_pass * max(income, 0.0) * size * split - fee


def firm_paths(firm: Firm, paths: Paths) -> Paths:
    """The paths with the firm's own funding in them, so the challenge and the funded year both pay it.

    The paths charge Binance's funding on the held exposure. A firm with a swap pays that swap on the same
    exposure instead (the charge scaled by the ratio of the rates), and a firm that charges nothing pays none.
    """
    rate = 0.0 if firm.funding_charged is False else SWAP_YEARLY.get(firm.name, FUNDING_DRAG_YEARLY)
    return paths._replace(funding=paths.funding * (rate / FUNDING_DRAG_YEARLY))


def attempts(firm: Firm, paths: Paths) -> list[Attempt]:
    """The firm scored at each pilot size on its own rule shape; both guard fills, the hourly one deciding."""
    cell, priced = to_cell(firm), firm_paths(firm, paths)
    score = score_rules(priced, cell, BOTH)
    optimistic = score_rules(priced, cell, Layers(True, True, True))
    out = []
    for size in PILOT_SIZES:
        if size > MAX_PER_FIRM:
            raise LabError(f"{size} exceeds the owner's cap of {MAX_PER_FIRM} per firm")
        fee = firm.fees.get(size)
        if score is None:
            blanks = [math.nan] * 5  # pass, stuck, days, survival, income
            out.append(
                Attempt(firm.name, size, fits(firm), firm.verified, firm.bots, fee, *blanks, None, math.nan)
            )
            continue
        income = score.income  # net of the firm's funding: it is inside the paths
        value = value_of(size, fee, score.p_pass, income, firm.split)
        out.append(
            Attempt(
                firm.name,
                size,
                fits(firm),
                firm.verified,
                firm.bots,
                fee,
                score.p_pass,
                score.stuck,
                score.median_days,
                score.p_survive,
                income,
                value,
                optimistic.p_pass if optimistic else math.nan,
                score.p_pass_decided,
                firm.fee_refund,
                firm.split,
            )
        )
    return out


LIFE_YEARS = 4  # an optimistic cap on how many years a funded account keeps paying


def lever_values(r: Attempt) -> list[float | None]:
    """Value per attempt under each lever, one at a time (sensitivities, not decision rows): the pass chance
    among decided attempts (what a firm without a clock converges to), the fee refunded with the first
    payout, and up to LIFE_YEARS funded years at the survival rate."""
    if r.fee is None or math.isnan(r.p_pass) or math.isnan(r.income_net):
        return [None, None, None]
    survive = 0.0 if math.isnan(r.p_survive) else r.p_survive
    paid = max(r.income_net, 0.0) * r.size * r.split  # mean payouts until a breach: survival is inside it
    decided = r.p_pass_decided * paid - r.fee
    refund = r.value + r.fee * r.p_pass * survive if r.refund else None
    years = min(1.0 / (1.0 - survive), LIFE_YEARS) if survive < 1.0 else LIFE_YEARS
    return [decided, refund, r.p_pass * paid * years - r.fee]


def ranked(rows: list[Attempt]) -> list[Attempt]:
    """Firms that fit the sub-family, with verified rules and automation allowed in writing, best value
    first (the hourly-fill bound)."""
    eligible = [r for r in rows if r.fits and r.verified and r.bots == "allowed" and r.value is not None]
    return sorted(eligible, key=lambda r: r.value, reverse=True)


def strategy_paths_for(store: Store) -> Paths:
    """The chosen strategy's paths at the decision cost level and its picked size."""
    paths = strategy_paths(store, load_inputs(store), COSTS)
    return paths[STRATEGY].scaled(PICKED[STRATEGY])


def best_line(top: Attempt) -> str:
    """The headline for the best eligible row: a recommendation only when its value per attempt is positive.

    The value is a point estimate on overlapping starts (about seven independent years); the bootstrap in
    `attempt.md` puts intervals of hundreds of dollars around such figures, so a small positive value is
    not distinguishable from zero either.
    """
    where = (
        f"{top.firm} at {top.size:,} USD (fee {top.fee:,.0f}), rough value per attempt {top.value:+,.0f} USD"
    )
    if top.value > 0:
        return (
            f"**Best eligible attempt:** {where}. This is a point estimate with a wide interval "
            "(see `attempt.md`), not a forecast."
        )
    return (
        f"**No eligible firm has a positive value per attempt.** The least bad is {where}: expect to lose "
        "about the fee, with a small chance of a larger gain."
    )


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
        "P(pass within a year), hourly fill",
        "stuck share",
        "median days",
        "P(survive 1y)",
        "net yearly income (swap or funding priced in)",
        "rough value per attempt",
        "P(pass), ideal stop (informational)",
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
        best_line(best[0])
        if best
        else (
            "**No firm is eligible yet**: eligibility needs a verified no-clock, static-floor rule set with "
            "automation allowed in writing."
        )
    )
    return "\n\n".join(
        [
            "# Firm allocator: the surveyed firms through the lab's rule family",
            "Generated by `lab research allocator`. Descriptive, no trials. Each firm's rule shape "
            "is mapped to "
            "the nearest family cell and the crypto trio at its picked size with both P2 layers is "
            "scored there "
            "at 30 bps per side; Binance perpetual funding is charged inside the simulated paths, and a "
            "firm's own swap or lack of funding is applied as the difference to the Binance rate "
            f"({FUNDING_DRAG_YEARLY:.1%} a year on the long side). Owner's limits: never above "
            f"{MAX_PER_FIRM:,} USD at one firm, pilot sizes "
            f"{' and '.join(f'{s:,}' for s in PILOT_SIZES)}, one paid attempt at a time. Firm facts "
            "come from "
            "`docs/research/prop-firms.md` and must be verified in writing before any fee is paid.",
            plan,
            "## Firms on their own rule shapes",
            cells,
            "## Every firm at each pilot size",
            markdown_table(columns, [list(r) for r in rows]),
            "## Eligible firms, best value first (fits, verified, automation allowed)",
            markdown_table(columns, [list(r) for r in best]) if best else "none",
            "## Sensitivities for the eligible firms (one lever at a time; optimistic, not decision rows)",
            markdown_table(
                [
                    "firm",
                    "size",
                    "value per attempt",
                    "if it ends like the decided attempts (no clock)",
                    "if the fee is refunded with the first payout",
                    f"if the account pays for up to {LIFE_YEARS} years",
                ],
                [[r.firm, r.size, r.value, *lever_values(r)] for r in best],
            ),
            "A firm that charges no funding or swap would add the whole funding charge back to the income; "
            "no surveyed firm states that in writing (FundedNext sells a swap-free add-on on a platform that "
            "forbids bots for US clients; HyroTrader does not state its funding terms), so that lever needs "
            "a written answer from the firm before it can be counted.",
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
