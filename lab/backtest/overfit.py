"""Overfitting checks across a whole family of agents (a parent and its clones).

Every evaluation of every family member is a trial, so a swarm of clones pays
for its own search: the Deflated Sharpe counts all of them, and the Probability
of Backtest Overfitting is computed over every distinct strategy that was
scored. Each strategy's validation returns are rebuilt from the code recorded
in its scorecard's git commit.
"""

from __future__ import annotations

import io
import subprocess
import tarfile
import tempfile
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.acceptance import BASE_TRIALS, load_strategy, period_of, trial_variance
from lab.backtest.engine import Costs
from lab.backtest.metrics import deflated_sharpe, sharpe
from lab.backtest.pbo import Pbo, pbo_cscv
from lab.errors import DataError
from lab.ledger import Ledger

PBO_BLOCKS = 16


class Trial(NamedTuple):
    """One distinct piece of code that was scored."""

    agent: str
    git_sha: str


class Family(NamedTuple):
    """Every trial of an agent family: distinct strategies, and the total number of evaluations."""

    strategies: list[Trial]
    evaluations: int


def root_of(root: Path, name: str) -> str:
    """The ancestor at the top of an agent's lineage."""
    seen = set()
    while name not in seen:
        seen.add(name)
        parent = Ledger(root / "agents" / name).state().parent
        if parent is None or not (root / "agents" / parent / "spec.yaml").exists():
            break
        name = parent
    return name


def collect_family(root: Path, name: str) -> Family:
    """All trials of every agent that shares `name`'s lineage root."""
    top = root_of(root, name)
    strategies: list[Trial] = []
    evaluations = 0
    for spec in sorted((root / "agents").glob("*/spec.yaml")):
        member = spec.parent.name
        if root_of(root, member) != top:
            continue
        for record in Ledger(spec.parent).state().evals:
            evaluations += 1
            sha = record.get("git_sha")
            trial = Trial(member, sha) if sha and not sha.endswith("-dirty") else None
            if trial and trial not in strategies:
                strategies.append(trial)
    return Family(strategies, evaluations)


def export_tools(root: Path, trial: Trial, dest: Path) -> Path:
    """Extract an agent's tools/ as committed at `trial.git_sha`; returns the agent directory."""
    archive = subprocess.run(
        ["git", "archive", "--format=tar", trial.git_sha, f"agents/{trial.agent}/tools"],
        cwd=root,
        capture_output=True,
        check=False,
    )
    if archive.returncode:
        raise DataError(f"cannot export {trial.agent} at {trial.git_sha}: {archive.stderr.decode().strip()}")
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(dest, filter="data")
    return dest / "agents" / trial.agent


def trial_returns(
    root: Path, trial: Trial, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp
) -> pd.Series:
    """Validation-period net returns of the code at that commit."""
    with tempfile.TemporaryDirectory() as tmp:
        agent_dir = export_tools(root, trial, Path(tmp))
        return period_of(load_strategy(agent_dir), bars, costs, start).returns.reset_index(drop=True)


class FamilyResult(NamedTuple):
    """Family-wide overfitting numbers for one candidate."""

    n_trials: int
    variance: float
    dsr: float
    pbo: Pbo


def family_check(
    root: Path, candidate: Trial, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp
) -> FamilyResult:
    """Deflated Sharpe with the whole family's trial count, and PBO across its strategies."""
    family = collect_family(root, candidate.agent)
    if candidate not in family.strategies:
        raise DataError(f"{candidate.agent} at {candidate.git_sha} was never scored")
    if len(family.strategies) < 2:
        raise DataError("the overfitting check needs at least two scored strategies")
    returns = {t: trial_returns(root, t, bars, costs, start) for t in family.strategies}
    chosen = returns[candidate]
    others = [sharpe(r) for t, r in returns.items() if t != candidate]
    n_trials = BASE_TRIALS + family.evaluations
    variance = trial_variance(others, sharpe(chosen), len(chosen))
    matrix = np.column_stack([r.to_numpy() for r in returns.values()])
    dsr = deflated_sharpe(chosen, n_trials, variance)
    return FamilyResult(n_trials, variance, dsr, pbo_cscv(matrix, PBO_BLOCKS))
