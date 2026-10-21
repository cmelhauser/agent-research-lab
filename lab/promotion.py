"""The conditions an agent's latest result must meet before it can be promoted or tested on the holdout."""

from __future__ import annotations

import subprocess
from pathlib import Path

from lab.errors import LabError
from lab.ledger import AgentState

CODE_DIRS = ("tools", "skills", "prompts")


def code_changed_since(agent_dir: Path, sha: str) -> bool:
    """Whether the agent's code (tools, skills, prompts) at HEAD differs from the evaluated commit."""
    result = subprocess.run(
        ["git", "diff", "--quiet", sha, "HEAD", "--", *CODE_DIRS],
        cwd=agent_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode > 1:
        raise LabError(f"{agent_dir.name}: cannot compare {sha} with HEAD: {result.stderr.strip()}")
    return result.returncode == 1


def reviewed_candidate(name: str, state: AgentState, agent_dir: Path | None = None) -> dict:
    """The latest eval record, if it passed on committed code, under the current lock, and was reviewed.

    Given the agent's folder, it also checks that the code at HEAD is the code that was evaluated and
    reviewed: a later commit to tools/, skills/ or prompts/ would otherwise be promoted unseen.
    Raises LabError naming the first unmet condition.
    """
    latest = state.latest_eval
    if latest is None or not latest["passed"]:
        raise LabError(f"{name}: latest eval did not pass; run `lab eval {name}` first")
    if latest["git_sha"] is None or latest["git_sha"].endswith("-dirty"):
        raise LabError(f"{name}: latest passing eval ran on uncommitted code; commit and re-run eval")
    if latest["evals_sha256"] != state.evals_sha256:
        raise LabError(f"{name}: evals were re-locked after the latest eval; re-run eval")
    if agent_dir is not None and code_changed_since(agent_dir, latest["git_sha"]):
        raise LabError(
            f"{name}: the code changed after the evaluated commit {latest['git_sha']}; re-run eval"
        )
    review = state.reviews[-1] if state.reviews else None
    if review is None or review["after_trial"] != latest["trial"] or review["verdict"] != "pass":
        raise LabError(f"{name}: needs a passing red-team review of trial {latest['trial']} (`lab review`)")
    return latest
