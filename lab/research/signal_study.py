"""One workflow for testing a family of pre-registered signals, used by every family.

1. Write the hypotheses down as directional scores, before testing anything.
2. Study them on development data only: IC, directional edge, half-sample sign
   stability, FDR correction across every test.
3. Pick the leads to confirm by rule (`preregistered_leads`) and commit before reading validation.
4. Confirm those leads once on the validation period, one-sided and Bonferroni-corrected.
Only confirmed signals are worth giving to a training run.
"""

from __future__ import annotations

import argparse
import math
from collections.abc import Callable
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.data.store import EVENT_TIME, Store
from lab.features.scoring import trigger
from lab.research import dev, timeframe
from lab.research.report import markdown_table
from lab.research.split import VALIDATION_START
from lab.research.stats import ALPHA, benjamini_hochberg, directional_edge, information_coefficient

HORIZONS = (1, 4, 12)  # 4-hour bars: 4h, 16h, 48h
Z_DETECT = 2.5


class Family(NamedTuple):
    """A set of pre-registered signals: how to compute them from bars, and how to describe them."""

    title: str
    description: str
    signals: Callable[[pd.DataFrame, Store], pd.DataFrame]
    command: str


def halves_agree(score: pd.Series, forward: pd.Series, horizon: int) -> bool:
    """True if the IC has the same sign in the first and second half of the usable sample."""
    valid = pd.concat([score, forward], axis=1).dropna().index
    half = len(valid) // 2
    first, second = valid[:half], valid[half:]
    ic_first = information_coefficient(score.loc[first], forward.loc[first], horizon).ic
    ic_second = information_coefficient(score.loc[second], forward.loc[second], horizon).ic
    return bool(ic_first * ic_second > 0)


def study_row(name: str, score: pd.Series, forward: pd.Series, horizon: int, cost_bps: float) -> dict:
    """One hypothesis at one horizon."""
    ic = information_coefficient(score, forward, horizon)
    edge = directional_edge(trigger(score), forward)
    return {
        "signal": name,
        "horizon": horizon,
        "n": ic.n,
        "ic": ic.ic,
        "p": ic.p_value,
        "events": edge.events,
        "edge_bps": edge.mean_bps,
        "net_bps": edge.mean_bps - cost_bps if edge.events else 0.0,
        "stable": halves_agree(score, forward, horizon),
    }


def study_table(bars: pd.DataFrame, signals: pd.DataFrame, cost_bps: float) -> pd.DataFrame:
    """IC, directional edge and half-sample sign stability for every hypothesis and horizon."""
    rows = [
        study_row(
            name, signals[name], timeframe.forward_log_return(bars["close"], horizon), horizon, cost_bps
        )
        for horizon in HORIZONS
        for name in signals
    ]
    table = pd.DataFrame(rows)
    table["q"] = benjamini_hochberg(table["p"].tolist())
    return table


def preregistered_leads(table: pd.DataFrame, count: int = 2) -> pd.DataFrame:
    """The leads to confirm on validation, chosen mechanically from development results.

    For each signal take the horizon with the largest absolute IC among those whose sign agreed in both
    halves of the sample, then keep the `count` signals with the largest absolute IC. Choosing by rule
    (and committing the choice before validation is read) keeps the confirmation to `count` tests.
    """
    stable = table[table["stable"]]
    best = stable.loc[stable.groupby("signal")["ic"].apply(lambda s: s.abs().idxmax())]
    ranked = best.reindex(best["ic"].abs().sort_values(ascending=False).index)
    return ranked.head(count).reset_index(drop=True)


def lead_text(lead) -> str:
    """One pre-registered lead, with the sign its development IC predicts."""
    return f"{lead.signal} at {lead.horizon} bars, expected IC sign {'+' if lead.ic > 0 else '-'}"


def detectable_ic(n: int, horizon: int) -> float:
    """Smallest rank correlation a sample of `n` bars can show at about 99% significance."""
    return Z_DETECT / math.sqrt(max(n // horizon, 1))


def one_sided_p(ic: float, p_two_sided: float, expected_sign: float) -> float:
    """p-value for an IC at least as far as observed in the direction development data predicted."""
    return p_two_sided / 2.0 if ic * expected_sign > 0 else 1.0 - p_two_sided / 2.0


def development_table(family: Family, store: Store, cost_bps: float) -> pd.DataFrame:
    """The development-period study of a family."""
    bars = dev.dev_bars("4h", store)
    return study_table(bars, family.signals(bars, store), cost_bps)


def confirm_leads(family: Family, store: Store, cost_bps: float) -> pd.DataFrame:
    """Validation-period IC and net edge of each pre-registered lead."""
    leads = preregistered_leads(development_table(family, store, cost_bps))
    bars = dev.training_bars("4h", store)
    signals = family.signals(bars, store)
    inside = (bars[EVENT_TIME] >= VALIDATION_START).to_numpy()
    rows = []
    for lead in leads.itertuples():
        forward = timeframe.forward_log_return(bars["close"], lead.horizon)[inside]
        score = float(np.sign(lead.ic)) * signals[lead.signal][inside]
        ic = information_coefficient(score, forward, lead.horizon)
        edge = directional_edge(trigger(score), forward)
        rows.append(
            {
                "signal": lead.signal,
                "horizon": lead.horizon,
                "dev_ic": lead.ic,
                "val_ic": ic.ic,
                "n": ic.n,
                "p": min(1.0, one_sided_p(ic.ic, ic.p_value, 1.0) * len(leads)),
                "events": edge.events,
                "net_bps": edge.mean_bps - cost_bps if edge.events else 0.0,
            }
        )
    return pd.DataFrame(rows)


def study_report(family: Family, store: Store, args: argparse.Namespace) -> str:
    """Pre-registered hypotheses of a family against BTC returns, development data only."""
    table = development_table(family, store, args.cost_bps)
    survivors = table[table["q"] < ALPHA]
    verdict = (
        "Hypotheses that survive correction: "
        + ", ".join(f"{r.signal} (h={r.horizon}, IC {r.ic:+.3f})" for r in survivors.itertuples())
        + "."
        if len(survivors)
        else f"**No hypothesis survives correction for the {len(table)} tests.**"
    )
    leads = preregistered_leads(table)
    typical_n = int(table["n"].median())
    ordered = table.reindex(table["ic"].abs().sort_values(ascending=False).index)
    columns = ["signal", "horizon", "n", "ic", "q", "events", "edge_bps", "net_bps", "stable"]
    return "\n\n".join(
        [
            f"# {family.title} (development data)",
            f"Generated by `lab research {family.command}`. "
            f"Development bars only (before {VALIDATION_START:%Y-%m-%d}); {family.description}, joined point "
            f"in time to 4-hour spot bars. {len(table)} tests, FDR-corrected together. Net edge assumes "
            f"{args.cost_bps:g} bps round trip.",
            verdict,
            f"With a median of {typical_n} usable bars, a rank correlation of about "
            f"{detectable_ic(typical_n, 1):.3f} (4h), {detectable_ic(typical_n, 4):.3f} (16h) or "
            f"{detectable_ic(typical_n, 12):.3f} (48h) is the smallest this sample could reliably show; "
            "smaller effects would not be detected.",
            markdown_table(
                [
                    "signal",
                    "horizon",
                    "n",
                    "IC",
                    "q",
                    "events",
                    "edge bps",
                    "net bps",
                    "same sign in both halves",
                ],
                ordered[columns].to_numpy().tolist(),
            ),
            "## Leads pre-registered for confirmation on validation data",
            "Chosen by rule, before the validation period was read: "
            + "; ".join(lead_text(r) for r in leads.itertuples())
            + ". They are not significant on development data; they are the most consistent.",
        ]
    )


def confirm_report(family: Family, store: Store, args: argparse.Namespace) -> str:
    """Confirm or reject a family's pre-registered leads on the validation period."""
    table = confirm_leads(family, store, args.cost_bps)
    confirmed = table[(table["p"] < ALPHA) & (table["net_bps"] > 0)]
    verdict = (
        "Confirmed on validation: " + ", ".join(confirmed["signal"]) + "."
        if len(confirmed)
        else "**Neither pre-registered lead is confirmed on validation data.**"
    )
    return "\n\n".join(
        [
            f"# {family.title}: leads on validation data",
            f"Generated by `lab research {family.command}-confirm`. The leads were chosen by rule from "
            "development data and committed before this report was run. "
            f"Validation period from {VALIDATION_START:%Y-%m-%d}; one-sided tests in the predicted "
            f"direction, Bonferroni-corrected for {len(table)} leads; net edge assumes "
            f"{args.cost_bps:g} bps round trip.",
            verdict,
            markdown_table(
                ["signal", "horizon", "dev IC", "validation IC", "n", "p (corrected)", "events", "net bps"],
                table.to_numpy().tolist(),
            ),
        ]
    )
