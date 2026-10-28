"""The memory swarm: agents are weighted by what the swarm remembers about how each has contributed.

Pre-registered in docs/research/preregistration-memory.md before any result was computed (trials 79 and 80).
One walk-forward pass: after each day the memory is updated with that day's gains, and the next day's weights
read only the memory. Pre-2025 data only.
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from lab.backtest.metrics import annualized_sharpe
from lab.data.store import Store
from lab.research.classical import PER_YEAR
from lab.research.gate import EVAL_START, SWARM, baselines, load, net_returns, stats_row, walk_forward
from lab.research.moments import judge_all
from lab.research.portfolio import yearly_rows
from lab.research.report import markdown_table
from lab.research.threads import CONTEXTS, contexts_from

HALF_LIFE, ETA, BLEND, MIN_CONTEXT, WARMUP = 90, 0.5, 0.5, 30, 365
N_TRIALS = 80
VARIANTS = ("memory-global", "memory-context")
GATE = "gate-trailing"
DECAY = 0.5 ** (1.0 / HALF_LIFE)


def memory_weights(memory: np.ndarray) -> np.ndarray:
    """0.5 x equal + 0.5 x softmax(0.5 x z-score of the memory)."""
    z = (memory - memory.mean()) / (memory.std() + 1e-12)
    tilt = np.exp(ETA * z)
    return BLEND / len(memory) + (1.0 - BLEND) * tilt / tilt.sum()


def daily_gains(returns: pd.DataFrame, scale: pd.DataFrame | None) -> np.ndarray:
    """Each agent's daily return over the equal mix, divided by `scale` (its prior volatility) when given."""
    values = returns.to_numpy()
    gains = values - values.mean(axis=1, keepdims=True)
    if scale is None:
        return gains
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.nan_to_num(gains / scale.reindex(returns.index).to_numpy(), nan=0.0, posinf=0.0, neginf=0.0)


def run_memory(
    returns: pd.DataFrame, context: pd.Series, by_context: bool, scale: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Daily agent weights: equal for the first WARMUP days, then from the memory known before each day.

    With `scale` (each agent's volatility known before the day) the daily gains are divided by it first.
    """
    n = returns.shape[1]
    overall, own = np.zeros(n), {c: np.zeros(n) for c in CONTEXTS}
    seen = dict.fromkeys(CONTEXTS, 0)
    weights = np.full(returns.shape, 1.0 / n)
    labels, gains = context.reindex(returns.index), daily_gains(returns, scale)
    for i in range(len(returns)):
        label = labels.iloc[i]
        if i >= WARMUP and isinstance(label, str):
            use = own[label] if by_context and seen[label] >= MIN_CONTEXT else overall
            weights[i] = memory_weights(use)
        overall = DECAY * overall + gains[i]
        if isinstance(label, str):
            own[label] = DECAY * own[label] + gains[i]
            seen[label] += 1
    return pd.DataFrame(weights, index=returns.index, columns=returns.columns)


def context_leaders(weights: pd.DataFrame, context: pd.Series) -> list[list[object]]:
    """The three agents with the largest average weight in each context (descriptive)."""
    rows = []
    for c in CONTEXTS:
        days = context.index[(context == c) & context.index.isin(weights.index)]
        if len(days):
            top = weights.loc[days].mean().sort_values(ascending=False).head(3)
            rows.append([c, ", ".join(f"{n} ({w:.3f})" for n, w in top.items())])
    return rows


def memory_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    returns, features = load(store)
    context = contexts_from(features)
    runs = {v: run_memory(returns, context, v == VARIANTS[1]) for v in VARIANTS}
    gate_weights = walk_forward(GATE, returns, features).weights
    after = returns.index >= EVAL_START
    nets = {v: net_returns(w[after], returns) for v, w in runs.items()}
    nets[GATE] = net_returns(gate_weights, returns)
    frame = pd.concat([baselines(returns), pd.DataFrame(nets)], axis=1).dropna()
    against_gate = judge_all(frame[[GATE, *VARIANTS]], VARIANTS, N_TRIALS, base=GATE)
    against_swarm = judge_all(frame[[SWARM, *VARIANTS]], VARIANTS, N_TRIALS, base=SWARM)
    replaces = [j.verdict.name for j in against_gate if j.verdict.qualifies or j.risk_reducer]
    decision = (
        "**Meets the rule against `gate-trailing`: "
        + ", ".join(f"`{n}`" for n in replaces)
        + ".** It goes to forward testing only."
        if replaces
        else "**No variant replaces `gate-trailing`.** The memory is kept as a forward-test candidate only."
    )

    def table(judged: list) -> str:
        """The judged variants as a markdown table."""
        return markdown_table(
            [
                "variant",
                "P(Sharpe higher)",
                "drawdown no larger",
                "DSR",
                "vol ratio",
                "replaces",
                "risk reducer",
            ],
            [
                [
                    j.verdict.name,
                    j.verdict.p_better,
                    j.verdict.drawdown_ok,
                    j.verdict.dsr,
                    j.vol_ratio,
                    j.verdict.qualifies,
                    j.risk_reducer,
                ]
                for j in judged
            ],
        )

    sharpes = {c: annualized_sharpe(frame[c], PER_YEAR) for c in frame}
    return "\n\n".join(
        [
            "# The memory swarm",
            "Generated by `lab research memory`. Pre-registered in `docs/research/preregistration-memory.md` "
            f"before any result was computed (trials 79 and 80, Deflated Sharpe at {N_TRIALS}). "
            f"{returns.shape[1]} agents, {len(frame)} evaluation days from {frame.index.min():%Y-%m-%d} "
            f"to {frame.index.max():%Y-%m-%d}, one walk-forward pass, 5 bps per unit of weight change. "
            "Data before 2025-01-01 only.",
            decision,
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [stats_row(c, frame[c]) for c in frame],
            ),
            "## Against `gate-trailing` (the pre-registered base)",
            table(against_gate),
            "## Against the equal-vote swarm (for information)",
            table(against_swarm),
            f"Sharpe: {', '.join(f'{c} {s:.3f}' for c, s in sharpes.items())}.",
            "## What the context memory favoured (average weight, descriptive)",
            markdown_table(
                ["context", "three largest average weights"],
                context_leaders(runs[VARIANTS[1]][after], context),
            ),
            "## Sharpe by calendar year",
            markdown_table(["year", *frame.columns], yearly_rows(frame)),
        ]
    )
