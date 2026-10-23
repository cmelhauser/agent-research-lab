"""Live-versus-paper shortfall for the pilot (`docs/PLAN-improvements.md` item 5).

Live portfolios rarely match their paper versions because of trading costs, discontinuous trading and missed
trades. This report splits the gap into what can be measured from the pilot's own logs: the fee and the move
against the sheet price on each fill (a rolling window as well as the whole record), the placed orders that
produced no fill the same UTC day, and the pilot's return against the model's. It is read-only and sends
nothing. The model assumes 30 bps a side (the lab's decision level), so a rolling cost above twice that is
flagged, the pilot plan's gate G1.
"""

from __future__ import annotations

from typing import NamedTuple

from lab.paper.pilot import when
from lab.research.report import markdown_table

WINDOW = 20  # fills in the rolling figure
MODEL_BPS = 30.0
LIMIT_MULTIPLE = 2.0


class Shortfall(NamedTuple):
    """The measured gap between the pilot and its paper model."""

    fills: int
    priced: int  # fills that carry a sheet price
    fee_bps: float | None
    slippage_bps: float | None
    rolling_cost_bps: float | None
    placed: int
    missed: int
    gap: float | None

    @property
    def cost_bps(self) -> float | None:
        """Mean fee plus slippage per priced fill, in basis points."""
        return None if self.fee_bps is None or self.slippage_bps is None else self.fee_bps + self.slippage_bps

    @property
    def over_limit(self) -> bool:
        """Whether the rolling cost is more than twice the model's."""
        return self.rolling_cost_bps is not None and self.rolling_cost_bps > LIMIT_MULTIPLE * MODEL_BPS


def fill_costs(events: list[dict]) -> list[tuple[float, float]]:
    """(fee, slippage) in basis points for each fill that has a sheet price, oldest first."""
    out = []
    for e in events:
        if e["kind"] != "fill" or not e.get("ref"):
            continue
        sign = 1.0 if e["side"] == "buy" else -1.0
        slip = sign * (e["price"] - e["ref"]) / e["ref"]
        out.append((1e4 * e["fee"] / (e["qty"] * e["price"]), 1e4 * slip))
    return out


def mean(values: list[float]) -> float | None:
    """The mean, or None for no values."""
    return sum(values) / len(values) if values else None


def missed_orders(events: list[dict], executions: list[dict]) -> tuple[int, int]:
    """(placed orders, of which no fill of that product and side was logged on the same UTC day)."""
    filled = {
        (when(e["time"]).strftime("%Y-%m-%d"), e["product"], e["side"]) for e in events if e["kind"] == "fill"
    }
    live = [r for r in executions if not r["dry"] and r["status"] == "placed"]
    return len(live), sum(1 for r in live if (r["date"], r["product"], r["side"]) not in filled)


def shortfall(
    events: list[dict], executions: list[dict], gap: float | None, window: int = WINDOW
) -> Shortfall:
    """Fee, slippage, rolling cost, missed orders and the tracking gap from the pilot's logs."""
    costs = fill_costs(events)
    recent = [fee + slip for fee, slip in costs[-window:]]
    placed, missed = missed_orders(events, executions)
    fills = sum(1 for e in events if e["kind"] == "fill")
    return Shortfall(
        fills,
        len(costs),
        mean([fee for fee, _ in costs]),
        mean([slip for _, slip in costs]),
        mean(recent),
        placed,
        missed,
        gap,
    )


def shortfall_text(found: Shortfall) -> str:
    """The report as markdown."""
    na = "n/a"
    rows = [
        ["fills / with a sheet price", f"{found.fills} / {found.priced}"],
        ["mean fee per fill (bps)", na if found.fee_bps is None else found.fee_bps],
        ["mean move against the sheet price (bps)", na if found.slippage_bps is None else found.slippage_bps],
        ["mean cost per fill (bps)", na if found.cost_bps is None else found.cost_bps],
        [
            f"rolling cost, last {WINDOW} fills (bps)",
            na if found.rolling_cost_bps is None else found.rolling_cost_bps,
        ],
        ["model cost per side (bps)", MODEL_BPS],
        ["orders placed / with no same-day fill", f"{found.placed} / {found.missed}"],
        ["tracking gap to the model (28 days)", na if found.gap is None else found.gap],
    ]
    verdict = (
        f"**The rolling cost is more than {LIMIT_MULTIPLE:.0f}x the model's: review (gate G1).**"
        if found.over_limit
        else "The rolling cost is within the gate's limit."
        if found.rolling_cost_bps is not None
        else "Too few priced fills to judge the cost."
    )
    return "\n\n".join(
        ["# Pilot shortfall against the paper model", markdown_table(["measure", "value"], rows), verdict]
    )
