"""Agent families: a parent and its clones share one search, so their trials are counted together."""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from lab.ledger import Ledger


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


def members(root: Path, name: str) -> list[str]:
    """Every agent that shares `name`'s lineage root, itself included, in name order."""
    top = root_of(root, name)
    return [
        spec.parent.name
        for spec in sorted((root / "agents").glob("*/spec.yaml"))
        if root_of(root, spec.parent.name) == top
    ]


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
