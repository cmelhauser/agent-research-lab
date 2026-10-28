"""Stage B: every gate in one place, then a single run on the locked holdout.

Stage A is the spec's in-loop screen on the validation period. Before the holdout
(2025-01-01 on) may be read, the candidate must also have passed red-team review,
a Deflated Sharpe at the screening level when counting every trial of the whole
agent family, a low Probability of Backtest Overfitting, and ablations showing
each layer helps. The holdout then runs once per agent (the ledger remembers) and
the agent is *certified* only if the pooled validation-plus-holdout evidence
clears a stricter bar: Deflated Sharpe and beta-neutral alpha t-statistic, with
a positive Sharpe on the holdout alone. The thresholds come from the simulations
in docs/research/acceptance-bar.md.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from lab.backtest import ablation, acceptance, lineage, overfit
from lab.backtest.engine import Costs
from lab.data.store import Store
from lab.errors import DataError, LabError
from lab.ledger import Ledger
from lab.promotion import reviewed_candidate
from lab.research import dev, timeframe
from lab.research.split import HOLDOUT_START, VALIDATION_START
from lab.spec import AgentSpec

SCREEN_DSR = 0.5  # before the holdout: the Sharpe at least beats what the whole search yields by luck
CERTIFY_DSR = 0.75  # after: calibrated to a 5% false-positive rate for the best of ~170 trials
CERTIFY_ALPHA_T = 2.0
PBO_MAX = 0.2


class Check(NamedTuple):
    """One acceptance gate."""

    name: str
    passed: bool
    detail: str


def _gate(name: str, run: Callable[[], tuple[bool, str]]) -> Check:
    """Run one acceptance gate and report it as a named check; a crash counts as a failed gate."""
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
    candidate = lineage.Trial(spec.name, state.latest_eval["git_sha"] if state.latest_eval else "")
    family: dict = {}

    def reviewed() -> tuple[bool, str]:
        """Gate: the latest eval passed on committed code and was red-team reviewed."""
        latest = reviewed_candidate(spec.name, state, spec.path)
        return True, f"trial {latest['trial']} passed and was reviewed at {latest['git_sha']}"

    def unused() -> tuple[bool, str]:
        """Gate: no agent of the family has run the one-shot holdout (it is spent per family)."""
        spent = spent_by(root, spec.name)
        return not spent, "the holdout has not been run" if not spent else f"already run by {spent[0]}"

    def deflated() -> tuple[bool, str]:
        """Gate: the Deflated Sharpe over the whole family reaches the screening level."""
        family["result"] = overfit.family_check(root, candidate, bars, costs, VALIDATION_START)
        r = family["result"]
        return r.dsr >= SCREEN_DSR, f"DSR {r.dsr:.3f} counting {r.n_trials} trials (need {SCREEN_DSR})"

    def not_overfit() -> tuple[bool, str]:
        """Gate: the Probability of Backtest Overfitting across the family is below the limit."""
        pbo = family["result"].pbo.pbo if "result" in family else None
        if pbo is None:
            raise DataError("needs the family check")
        return pbo < PBO_MAX, f"PBO {pbo:.2f} across the family (need below {PBO_MAX})"

    def ablated() -> tuple[bool, str]:
        """Gate: removing any of the strategy's layers makes it worse."""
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


def _ablations(root: Path, trial: lineage.Trial, bars, costs: Costs) -> list[ablation.Ablation]:
    """The ablation results of the candidate's strategy, rebuilt from its recorded commit."""
    with tempfile.TemporaryDirectory() as tmp:
        agent_dir = overfit.export_tools(root, trial, Path(tmp))
        strategy = acceptance.load_strategy(agent_dir)
        return ablation.run_ablations(agent_dir, strategy, bars, costs, VALIDATION_START)


class Certification(NamedTuple):
    """Whether the pooled out-of-sample evidence clears the stage B bar, and why not if it doesn't."""

    certified: bool
    failures: list[str]


def certify(pooled: dict[str, float], holdout: dict[str, float]) -> Certification:
    """Apply the stage B bar to pooled (validation plus holdout) and holdout-only metrics."""
    failures = [
        f"{name} {pooled[name]:.3f} is below {need}"
        for name, need in (("dsr", CERTIFY_DSR), ("alpha_t", CERTIFY_ALPHA_T))
        if pooled[name] < need
    ]
    if holdout["sharpe_period"] <= 0:
        failures.append("the holdout alone has a non-positive Sharpe")
    return Certification(not failures, failures)


def _score_out_of_sample(
    root: Path, candidate: lineage.Trial, family: overfit.FamilyResult, store: Store | None
) -> tuple[dict[str, float], dict[str, float]]:
    """Holdout-only and pooled (validation plus holdout) metrics for the candidate's committed code."""
    costs = Costs()
    with tempfile.TemporaryDirectory() as tmp:
        strategy = acceptance.load_strategy(overfit.export_tools(root, candidate, Path(tmp)))
        bars = timeframe.load_bars(store or Store(dev.data_dir()), "4h")
        out_of_sample = acceptance.run_period(strategy, bars, costs, HOLDOUT_START)
        pooled_period = acceptance.period_of(strategy, bars, costs, VALIDATION_START)
    pooled_variance = max(family.sharpe_variance, 1.0 / len(pooled_period.returns))
    return (
        acceptance.score(out_of_sample, family.n_trials, family.variance),
        acceptance.score(pooled_period, family.n_trials, pooled_variance),
    )


def spent_by(root: Path, name: str) -> list[str]:
    """The agents of `name`'s family that have already run the holdout (rule v2: spent per family)."""
    return [m for m in lineage.members(root, name) if Ledger(root / "agents" / m).state().holdouts]


def run_holdout(root: Path, spec: AgentSpec, store: Store | None = None) -> dict:
    """Run the candidate once on the holdout, record it in the ledger, and return the outcome."""
    ledger = Ledger(spec.path)
    state = ledger.state()
    spent = spent_by(root, spec.name)
    if spent:
        raise LabError(f"{spec.name}: the holdout was already run (by {spent[0]}, same family)")
    candidate = lineage.Trial(spec.name, reviewed_candidate(spec.name, state, spec.path)["git_sha"])
    family = overfit.family_check(root, candidate, dev.training_bars("4h", store), Costs(), VALIDATION_START)
    metrics, pooled = _score_out_of_sample(root, candidate, family, store)
    verdict = certify(pooled, metrics)
    ledger.append(
        "holdout",
        git_sha=candidate.git_sha,
        metrics=metrics,
        pooled=pooled,
        criteria={str(c): c.check(metrics.get(c.metric)) for c in spec.acceptance},
        passed=verdict.certified,
        failures=verdict.failures,
        n_trials=family.n_trials,
    )
    return {
        "metrics": metrics,
        "pooled": pooled,
        "passed": verdict.certified,
        "failures": verdict.failures,
        "n_trials": family.n_trials,
    }
