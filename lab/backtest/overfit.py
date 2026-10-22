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
from lab.backtest.lineage import Trial, collect_family
from lab.backtest.metrics import deflated_sharpe, sharpe
from lab.backtest.pbo import Pbo, pbo_cscv
from lab.errors import DataError

PBO_BLOCKS = 16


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
    sharpe_variance: float


def distinct_returns(scored: dict[Trial, pd.Series], candidate: Trial) -> dict[Trial, pd.Series]:
    """One entry per distinct return series, the candidate first. Scoring unchanged tools at another commit
    gives a copy of the same series, which would count as an extra configuration that ranks below the winner
    and lower the Probability of Backtest Overfitting."""
    kept: dict[bytes, Trial] = {}
    for trial in [candidate, *[t for t in scored if t != candidate]]:
        kept.setdefault(scored[trial].to_numpy().tobytes(), trial)
    return {trial: scored[trial] for trial in kept.values()}


def family_check(
    root: Path, candidate: Trial, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp
) -> FamilyResult:
    """Deflated Sharpe with the whole family's trial count, and PBO across its strategies."""
    family = collect_family(root, candidate.agent)
    if candidate not in family.strategies:
        raise DataError(f"{candidate.agent} at {candidate.git_sha} was never scored")
    if len(family.strategies) < 2:
        raise DataError("the overfitting check needs at least two scored strategies")
    scored = {t: trial_returns(root, t, bars, costs, start) for t in family.strategies}
    returns = distinct_returns(scored, candidate)
    if len(returns) < 2:
        raise DataError(
            "the overfitting check needs at least two distinct strategies (identical returns count once)"
        )
    chosen = returns[candidate]
    others = [sharpe(r) for t, r in returns.items() if t != candidate]
    n_trials = BASE_TRIALS + family.evaluations
    variance = trial_variance(others, sharpe(chosen), len(chosen))
    matrix = np.column_stack([r.to_numpy() for r in returns.values()])
    dsr = deflated_sharpe(chosen, n_trials, variance)
    spread = float(np.var([*others, sharpe(chosen)], ddof=1))
    return FamilyResult(n_trials, variance, dsr, pbo_cscv(matrix, PBO_BLOCKS), spread)
