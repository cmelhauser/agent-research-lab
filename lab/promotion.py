"""The conditions an agent's latest result must meet before it can be promoted or tested on the holdout."""

from __future__ import annotations

from lab.errors import LabError
from lab.ledger import AgentState


def reviewed_candidate(name: str, state: AgentState) -> dict:
    """The latest eval record, if it passed on committed code, under the current lock, and was reviewed.

    Raises LabError naming the first unmet condition.
    """
    latest = state.latest_eval
    if latest is None or not latest["passed"]:
        raise LabError(f"{name}: latest eval did not pass; run `lab eval {name}` first")
    if latest["git_sha"] is None or latest["git_sha"].endswith("-dirty"):
        raise LabError(f"{name}: latest passing eval ran on uncommitted code; commit and re-run eval")
    if latest["evals_sha256"] != state.evals_sha256:
        raise LabError(f"{name}: evals were re-locked after the latest eval; re-run eval")
    review = state.reviews[-1] if state.reviews else None
    if review is None or review["after_trial"] != latest["trial"] or review["verdict"] != "pass":
        raise LabError(f"{name}: needs a passing red-team review of trial {latest['trial']} (`lab review`)")
    return latest
