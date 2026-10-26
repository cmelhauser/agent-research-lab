"""Optimising the attempt: stage policies, regime-timed starts and bootstrap intervals (trials 86 to 92).

Pre-registered in docs/research/preregistration-attempt.md before any result was computed. A policy uses one
strategy and size in the challenge phases and another in the funded year; firms are scored on their own rule
shapes by the allocator's corrected formula. The paths are the approximate ones of `gate_prop`.
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.data.store import Store
from lab.research.allocator import FIRMS_FILE, Firm, firm_paths, load_firms, to_cell, value_of
from lab.research.gate import VARIANTS, load, walk_forward
from lab.research.gate_prop import Strategy, make_strategy, swarm_weights
from lab.research.pool import agent_book
from lab.research.prop import (
    BOTH,
    EVERY,
    MIN_STARTS,
    YEAR,
    Layers,
    Paths,
    RuleSet,
    Score,
    funded_year,
    run_evaluation,
)
from lab.research.report import markdown_table
from lab.research.threads import CONTEXTS, contexts_from

FIRMS = ("HyroTrader", "Velotrade")
SIZE = 50_000
BLOCK, RESAMPLES, SEED = 30, 100, 0
MIN_GAIN, MIN_SHARE = 100.0, 0.80
UP = CONTEXTS[:2]  # the 60-day trend is up, calm or volatile
SWARM, GATE = "swarm-4", "gate-trailing"


class Policy(NamedTuple):
    """A challenge strategy and a funded strategy, already scaled, on one calendar."""

    name: str
    challenge: Paths
    funded: Paths
    timed: bool = False


def score_staged(
    challenge: Paths, funded: Paths, spec: RuleSet, layers: Layers = BOTH, allowed: np.ndarray | None = None
) -> Score | None:
    """Like `prop.score_rules` with the funded year run on another strategy, and optionally only the starts
    on days where `allowed` is true."""
    starts = np.arange(0, max(len(challenge.daily) - YEAR, 0), EVERY)
    if allowed is not None:
        starts = starts[allowed[starts]]
    if len(starts) < MIN_STARTS:
        return None
    outcome = run_evaluation(challenge, spec, starts, layers)
    passed = (outcome.result == 1) & (outcome.days <= YEAR)
    failed = (outcome.result == 0) & (outcome.days <= YEAR)
    decided = outcome.result >= 0
    survives, paid = funded_year(funded, spec, starts[passed] + outcome.days[passed], layers)
    return Score(
        spec,
        float(passed.mean()),
        float((~passed & ~failed).mean()),
        float((outcome.result == 1).sum() / decided.sum()) if decided.any() else math.nan,
        float(np.median(outcome.days[passed])) if passed.any() else math.nan,
        float(survives.mean()) if survives.size else math.nan,
        float(np.median(paid)) if paid.size else math.nan,
        len(starts),
    )


def policy_value(
    firm: Firm, policy: Policy, allowed: np.ndarray | None = None
) -> tuple[float, float, float, float]:
    """(P(pass), P(survive), net yearly income, value per attempt at $50k) for a policy at a firm."""
    mask = allowed if policy.timed else None
    challenge, funded = firm_paths(firm, policy.challenge), firm_paths(firm, policy.funded)
    score = score_staged(challenge, funded, to_cell(firm), BOTH, mask)
    if score is None or math.isnan(score.p_survive) or math.isnan(score.income):
        return (math.nan,) * 4
    value = value_of(SIZE, firm.fees.get(SIZE), score.p_pass, score.income, firm.split)
    return score.p_pass, score.p_survive, score.income, math.nan if value is None else value


def resample(paths: Paths, index: np.ndarray) -> Paths:
    """The same days in another order."""
    return Paths(
        paths.daily[index], paths.closes[index], paths.lows[index], paths.funding[index], paths.per_side
    )


def block_index(n: int, rng: np.random.Generator, block: int = BLOCK) -> np.ndarray:
    """A circular block-bootstrap ordering of n days."""
    starts = rng.integers(0, n, size=math.ceil(n / block))
    return np.concatenate([(s + np.arange(block)) % n for s in starts])[:n]


def bootstrap_values(
    firm: Firm, policies: list[Policy], allowed: np.ndarray, resamples: int = RESAMPLES
) -> dict[str, np.ndarray]:
    """Value per attempt of every policy over the same block resamples of the days."""
    rng = np.random.default_rng(SEED)
    n = len(policies[0].challenge.daily)
    out = {p.name: np.full(resamples, math.nan) for p in policies}
    for k in range(resamples):
        index = block_index(n, rng)
        for p in policies:
            moved = Policy(p.name, resample(p.challenge, index), resample(p.funded, index), p.timed)
            out[p.name][k] = policy_value(firm, moved, allowed[index])[3]
    return out


def start_contexts(policy: Policy, firm: Firm, labels: pd.Series) -> list[list[object]]:
    """P(pass within a year) of the policy's challenge by the context of the start day."""
    cell = to_cell(firm)
    starts = np.arange(0, max(len(policy.challenge.daily) - YEAR, 0), EVERY)
    outcome = run_evaluation(policy.challenge, cell, starts, BOTH)
    passed = (outcome.result == 1) & (outcome.days <= YEAR)
    where = labels.iloc[starts].to_numpy()
    return [
        [c, int((where == c).sum()), float(passed[where == c].mean()) if (where == c).any() else math.nan]
        for c in CONTEXTS
    ]


def adopted(
    name: str,
    values: dict[str, dict[str, np.ndarray]],
    points: dict[str, dict[str, float]],
    best: dict[str, str],
) -> bool:
    """The pre-registered rule at every firm: a point value at least $100 above that firm's best baseline,
    and a higher value in at least 80% of the bootstrap resamples."""
    for firm in values:
        base = best[firm]
        better = points[firm][name] >= points[firm][base] + MIN_GAIN
        share = float(np.nanmean(values[firm][name] > values[firm][base]))
        if not (better and share >= MIN_SHARE):
            return False
    return True


def build_policies(strategies: dict[str, Strategy]) -> tuple[list[Policy], list[Policy]]:
    """The baselines (one strategy and size throughout) and the six stage policies."""
    swarm, gate = strategies[SWARM], strategies[GATE]

    def scaled(s: Strategy, size: float) -> Paths:
        """The strategy's paths at `size`, never above its unlevered limit."""
        return s.paths.scaled(min(size, s.unlevered_limit))

    baselines = [
        Policy("swarm-4 at 1.0", scaled(swarm, 1.0), scaled(swarm, 1.0)),
        Policy("gate at 1.0", scaled(gate, 1.0), scaled(gate, 1.0)),
        Policy("gate at 2.0", scaled(gate, 2.0), scaled(gate, 2.0)),
    ]
    staged = []
    for c_name, c_paths in (
        ("swarm-4 at its limit", swarm.paths.scaled(swarm.unlevered_limit)),
        ("gate at 2.0", scaled(gate, 2.0)),
    ):
        for size in (1.0, 1.5, 2.0):
            staged.append(Policy(f"{c_name} then gate at {size:.1f}", c_paths, scaled(gate, size)))
    return baselines, staged


def strategies_for(store: Store) -> tuple[dict[str, Strategy], pd.Series]:
    """The swarm and the gate as simulator strategies, and the start-day context labels on their calendar."""
    returns, features = load(store, holdout=True)
    held = agent_book(store, cut=lambda frame: frame, end=None)[1].reindex(returns.index)
    weights = walk_forward(VARIANTS[0], returns, features).weights
    strategies = {
        GATE: make_strategy(store, GATE, weights, returns, held),
        SWARM: make_strategy(store, SWARM, swarm_weights(returns.columns, weights.index), returns, held),
    }
    labels = contexts_from(features).reindex(weights.index).fillna("unknown")
    return strategies, labels


def point_rows(
    firms: list[Firm], policies: list[Policy], allowed: np.ndarray
) -> tuple[list[list[object]], dict[str, dict[str, float]]]:
    """Each policy's point figures at each firm, and the values by firm and policy."""
    rows: list[list[object]] = []
    points: dict[str, dict[str, float]] = {firm.name: {} for firm in firms}
    for firm in firms:
        for policy in policies:
            pass_p, survive, income, value = policy_value(firm, policy, allowed)
            points[firm.name][policy.name] = value
            rows.append([firm.name, policy.name, pass_p, survive, income, value])
    return rows, points


def interval_rows(
    firms: list[Firm],
    candidates: list[Policy],
    values: dict[str, dict[str, np.ndarray]],
    best: dict[str, str],
) -> list[list[object]]:
    """The bootstrap summary of every policy at every firm."""
    rows = []
    for firm in firms:
        mine = values[firm.name]
        for policy in candidates:
            draws = mine[policy.name]
            rows.append(
                [
                    firm.name,
                    policy.name,
                    float(np.nanpercentile(draws, 5)),
                    float(np.nanmedian(draws)),
                    float(np.nanpercentile(draws, 95)),
                    float(np.nanmean(draws > mine[best[firm.name]])),
                ]
            )
    return rows


class Study(NamedTuple):
    """Everything the report needs."""

    firms: list[Firm]
    rows: list[list[object]]
    points: dict[str, dict[str, float]]
    best: dict[str, str]
    candidates: list[Policy]
    adopted: list[str]
    values: dict[str, dict[str, np.ndarray]]
    labels: pd.Series
    first: Policy


def best_of(names: list[str], values: dict[str, float]) -> str:
    """The name with the highest value (an undefined value never wins)."""
    return max(names, key=lambda n: _finite(values[n]))


def best_baselines(points: dict[str, dict[str, float]], names: list[str]) -> dict[str, str]:
    """The baseline with the highest value at each firm."""
    return {firm: best_of(names, mine) for firm, mine in points.items()}


def add_timed(
    firms: list[Firm], staged: list[Policy], points: dict[str, dict[str, float]], allowed: np.ndarray
) -> tuple[Policy, list[list[object]]]:
    """The regime-timed variant of the best stage policy, scored and recorded in `points`."""
    top = max(staged, key=lambda p: min(points[name][p.name] for name in points))
    timed = Policy(f"{top.name}, starts in uptrends only", top.challenge, top.funded, True)
    rows, more = point_rows(firms, [timed], allowed)
    for name, mine in more.items():
        points[name].update(mine)
    return timed, rows


def run_study(store: Store) -> Study:
    """Evaluate every policy, the timed variant of the best one, and the bootstrap."""
    strategies, labels = strategies_for(store)
    baselines, staged = build_policies(strategies)
    firms = [f for f in load_firms(FIRMS_FILE) if f.name in FIRMS]
    allowed = labels.isin(UP).to_numpy()
    rows, points = point_rows(firms, [*baselines, *staged], allowed)
    best = best_baselines(points, [p.name for p in baselines])
    timed, timed_rows = add_timed(firms, staged, points, allowed)
    candidates = [*baselines, *staged, timed]
    values = {f.name: bootstrap_values(f, candidates, allowed) for f in firms}
    winners = [p.name for p in [*staged, timed] if adopted(p.name, values, points, best)]
    return Study(firms, rows + timed_rows, points, best, candidates, winners, values, labels, baselines[0])


def attempt_text(study: Study) -> str:
    """The report for a finished study."""
    verdict = (
        "**Adopted for the pilot plan: " + ", ".join(f"`{w}`" for w in study.adopted) + ".**"
        if study.adopted
        else "**No stage or timing policy is adopted**, so the pilot plan keeps one strategy and size."
    )
    intro = (
        "Generated by `lab research attempt`. Pre-registered in `docs/research/preregistration-attempt.md` "
        f"before any result was computed (trials 86 to 92). Approximate paths from `gate-prop` over "
        f"{len(study.labels)} days (the 2025+ days included), $50k accounts at the two eligible firms, the "
        f"allocator's corrected value formula, {RESAMPLES} circular block resamples of {BLOCK} days."
    )
    best = ", ".join(f"{firm}: {name}" for firm, name in study.best.items())
    rule = (
        f"Best baseline per firm: {best}. A policy is adopted only if, at both firms, its point value is at "
        f"least ${MIN_GAIN:.0f} above the best baseline's and it beats it in at least {MIN_SHARE:.0%} of the "
        "resamples. The paths are approximate and the policies are tested on the history they were chosen "
        "on: only a pilot or forward data confirm them."
    )
    contexts = [[f.name, *row] for f in study.firms for row in start_contexts(study.first, f, study.labels)]
    return "\n\n".join(
        [
            "# Optimising the attempt",
            intro,
            verdict,
            markdown_table(
                ["firm", "policy", "P(pass in a year)", "P(survive)", "net yearly income", "value"],
                study.rows,
            ),
            "## Bootstrap: value per attempt (paired resamples) and the share beating the best baseline",
            markdown_table(
                ["firm", "policy", "5th percentile", "median", "95th percentile", "beats best baseline"],
                interval_rows(study.firms, study.candidates, study.values, study.best),
            ),
            "## Pass rate of the first baseline by the context of the start day",
            markdown_table(["firm", "context", "starts", "P(pass in a year)"], contexts),
            rule,
        ]
    )


def attempt_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered comparison."""
    return attempt_text(run_study(store))


def _finite(value: float) -> float:
    """-inf for an undefined value, so it never wins a comparison."""
    return -math.inf if math.isnan(value) else value
