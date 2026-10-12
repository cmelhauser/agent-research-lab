"""Training-run bookkeeping: progress against the budget, and builder diff checks."""

from __future__ import annotations

import subprocess
from pathlib import Path, PurePosixPath

from lab.budget import Budget, BudgetTracker
from lab.errors import LabError
from lab.guard import agent_part, builder_may_write
from lab.ledger import LEDGER, AgentState
from lab.spec import AgentSpec

# Written by `lab` itself, not by the builder: `lab train start` and `lab eval`
# append to these mid-run, and the guard keeps builders out of them.
LAB_OWNED = ("runs", LEDGER)


def higher_is_better(spec: AgentSpec) -> bool:
    """Direction of the primary metric, taken from its acceptance criterion."""
    for c in spec.acceptance:
        if c.metric == spec.primary_metric:
            return c.op not in ("<", "<=")
    return True


def train_status(spec: AgentSpec, state: AgentState) -> dict:
    """Rounds run so far in the open training run, and whether to stop."""
    run = state.train_run
    if run is None:
        raise LabError(f"{spec.name}: no training run in progress; run `lab train start {spec.name}`")
    evals = [e for e in state.evals if e["ts"] > run["ts"]]
    up = higher_is_better(spec)
    tracker = BudgetTracker(Budget(**run["budget"]), higher_is_better=up)
    worst = float("-inf") if up else float("inf")
    for e in evals:
        tracker.record(worst if e.get("primary") is None else e["primary"])
    passed = bool(evals) and evals[-1]["passed"]
    return {
        "agent": spec.name,
        "run_id": run["run_id"],
        "base_sha": run["base_sha"],
        "rounds": len(evals),
        "max_iterations": run["budget"]["max_iterations"],
        "scores": [e.get("primary") for e in evals],
        "passed": passed,
        "stop_reason": tracker.stop_reason(passed),
    }


def changed_paths(root: Path) -> list[str]:
    """Every modified, staged, or untracked path in the repo (gitignored files excluded)."""
    try:
        out = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            cwd=root,
            capture_output=True,
            check=True,
        ).stdout.decode()
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        raise LabError(f"{root} is not a git repository") from e
    paths, entries = [], out.split("\0")
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if not entry:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":  # renames and copies are followed by the original path
            paths.append(entries[i])
            i += 1
    return paths


def lab_owned(rel: PurePosixPath, agent: str) -> bool:
    """One of `lab`'s own records for `agent` (its runs/ or ledger.jsonl)."""
    return agent_part(rel) in LAB_OWNED and rel.parts[1] == agent


def diff_violations(root: Path, agent: str) -> list[str]:
    """Changed paths a builder working on `agent` was not allowed to touch.

    The agent's own lab-written records don't count, the same way `git_sha`
    ignores them: a run appends to the ledger before the round is audited.
    """
    return [
        p
        for p in changed_paths(root)
        if not lab_owned(PurePosixPath(p), agent)
        and not (builder_may_write(PurePosixPath(p)) and PurePosixPath(p).parts[1] == agent)
    ]
