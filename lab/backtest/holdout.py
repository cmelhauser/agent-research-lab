"""Final acceptance: every gate in one place, then a single run on the locked holdout.

The holdout (2025-01-01 on) is read only after the candidate has passed its
in-loop criteria and red-team review, a Deflated Sharpe that counts every trial
of the whole agent family, a low Probability of Backtest Overfitting, and
ablations showing each layer helps. It can be run once per agent: the ledger
remembers.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from lab.backtest import ablation, acceptance, overfit
from lab.backtest.engine import Costs
from lab.data.store import Store
from lab.errors import DataError, LabError
from lab.ledger import Ledger
from lab.promotion import reviewed_candidate
from lab.research import dev, timeframe
from lab.research.split import HOLDOUT_START, VALIDATION_START
from lab.spec import AgentSpec

DSR_REQUIRED = 0.95
PBO_MAX = 0.2


class Check(NamedTuple):
    """One acceptance gate."""

    name: str
    passed: bool
    detail: str


def _gate(name: str, run: Callable[[], tuple[bool, str]]) -> Check:
    try:
        passed, detail = run()
    except (DataError, LabError) as e:
        return Check(name, False, str(e))
    return Check(name, passed, detail)


def acceptance_checks(root: Path, spec: AgentSpec, store: Store | None = None) -> list[Check]:
    """Every gate a candidate must clear before the holdout may be read."""
    state = Ledger(spec.path).state()
    costs = Costs()
    bars = dev.training_bars("4h", store)
    candidate = overfit.Trial(spec.name, state.latest_eval["git_sha"] if state.latest_eval else "")
    family: dict = {}

    def reviewed() -> tuple[bool, str]:
        latest = reviewed_candidate(spec.name, state)
        return True, f"trial {latest['trial']} passed and was reviewed at {latest['git_sha']}"

    def unused() -> tuple[bool, str]:
        return not state.holdouts, "the holdout has not been run" if not state.holdouts else "already run"

    def deflated() -> tuple[bool, str]:
        family["result"] = overfit.family_check(root, candidate, bars, costs, VALIDATION_START)
        r = family["result"]
        return r.dsr >= DSR_REQUIRED, f"DSR {r.dsr:.3f} counting {r.n_trials} trials (need {DSR_REQUIRED})"

    def not_overfit() -> tuple[bool, str]:
        pbo = family["result"].pbo.pbo if "result" in family else None
        if pbo is None:
            raise DataError("needs the family check")
        return pbo < PBO_MAX, f"PBO {pbo:.2f} across the family (need below {PBO_MAX})"

    def ablated() -> tuple[bool, str]:
        with_layers = _ablations(root, candidate, bars, costs)
        if not with_layers:
            raise DataError("strategy defines no ablations()")
        detail = ", ".join(f"{a.layer}: {a.sharpe_without:.4f} vs {a.sharpe_full:.4f}" for a in with_layers)
        return all(a.helps for a in with_layers), detail

    return [
        _gate("passed in-loop criteria and red-team review", reviewed),
        _gate("holdout unused", unused),
        _gate("family-wide Deflated Sharpe", deflated),
        _gate("probability of backtest overfitting", not_overfit),
        _gate("every layer helps (ablation)", ablated),
    ]


def _ablations(root: Path, trial: overfit.Trial, bars, costs: Costs) -> list[ablation.Ablation]:
    with tempfile.TemporaryDirectory() as tmp:
        agent_dir = overfit.export_tools(root, trial, Path(tmp))
        strategy = acceptance.load_strategy(agent_dir)
        return ablation.run_ablations(agent_dir, strategy, bars, costs, VALIDATION_START)


def run_holdout(root: Path, spec: AgentSpec, store: Store | None = None) -> dict:
    """Run the candidate once on the holdout, record it in the ledger, and return the outcome."""
    ledger = Ledger(spec.path)
    state = ledger.state()
    if state.holdouts:
        raise LabError(f"{spec.name}: the holdout was already run")
    candidate = overfit.Trial(spec.name, reviewed_candidate(spec.name, state)["git_sha"])
    costs = Costs()
    validation = dev.training_bars("4h", store)
    family = overfit.family_check(root, candidate, validation, costs, VALIDATION_START)
    with tempfile.TemporaryDirectory() as tmp:
        strategy = acceptance.load_strategy(overfit.export_tools(root, candidate, Path(tmp)))
        bars = timeframe.load_bars(store or Store(dev.data_dir()), "4h")
        period = acceptance.run_period(strategy, bars, costs, HOLDOUT_START)
    metrics = acceptance.score(period, family.n_trials, family.variance)
    results = {c.metric: c.check(metrics.get(c.metric)) for c in spec.acceptance}
    ledger.append(
        "holdout",
        git_sha=candidate.git_sha,
        metrics=metrics,
        criteria={str(c): results[c.metric] for c in spec.acceptance},
        passed=all(results.values()),
        n_trials=family.n_trials,
    )
    return {"metrics": metrics, "passed": all(results.values()), "n_trials": family.n_trials}
