"""Agent spec (agents/<name>/spec.yaml): goal, acceptance criteria, budget."""

from __future__ import annotations

import math
import operator
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from lab.errors import LabError

OPS = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
}
SPEC_KEYS = {"name", "goal", "primary_metric", "acceptance", "budget", "eval_timeout_s"}
DEFAULT_EVAL_TIMEOUT_S = 600


@dataclass(frozen=True)
class Criterion:
    """One acceptance check, e.g. `sharpe >= 1.0`."""

    metric: str
    op: str
    threshold: float

    def check(self, value: float | None) -> bool:
        """True if the metric is present and satisfies the threshold."""
        return value is not None and OPS[self.op](value, self.threshold)

    def __str__(self) -> str:
        """The criterion as text, for example `dsr >= 0.5`."""
        return f"{self.metric} {self.op} {self.threshold}"


@dataclass(frozen=True)
class AgentSpec:
    """Parsed and validated spec.yaml."""

    name: str
    goal: str
    primary_metric: str
    acceptance: list[Criterion]
    path: Path
    budget: dict = field(default_factory=dict)
    eval_timeout_s: int = DEFAULT_EVAL_TIMEOUT_S


def _criterion(agent: str, raw: dict) -> Criterion:
    """A validated acceptance criterion from its raw spec entry."""
    try:
        metric, op, threshold = raw["metric"], raw["op"], float(raw["threshold"])
    except (KeyError, TypeError, ValueError) as e:
        raise LabError(f"{agent}: each criterion needs metric, op, and numeric threshold") from e
    if op not in OPS:
        raise LabError(f"{agent}: unknown op {op!r}; expected one of {sorted(OPS)}")
    if not math.isfinite(threshold):
        raise LabError(f"{agent}: threshold for {metric!r} must be finite")
    return Criterion(metric, op, threshold)


def load_spec(agent_dir: Path) -> AgentSpec:
    """Load and validate agents/<name>/spec.yaml."""
    spec_path = agent_dir / "spec.yaml"
    if not spec_path.exists():
        raise LabError(f"no agent at {agent_dir} (missing spec.yaml)")
    try:
        raw = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise LabError(f"{spec_path}: invalid YAML ({e})") from e
    if not isinstance(raw, dict):
        raise LabError(f"{spec_path}: expected a mapping at the top level")
    unknown = set(raw) - SPEC_KEYS
    if unknown:
        raise LabError(f"{spec_path}: unknown keys {sorted(unknown)}")
    if raw.get("name") != agent_dir.name:
        raise LabError(f"spec name {raw.get('name')!r} does not match directory {agent_dir.name!r}")
    if not raw.get("goal"):
        raise LabError(f"{spec_path}: goal is required")

    criteria = [_criterion(agent_dir.name, c) for c in raw.get("acceptance") or []]
    if not criteria:
        raise LabError(f"{spec_path}: needs at least one acceptance criterion")
    budget = raw.get("budget") or {}
    if not isinstance(budget, dict):
        raise LabError(f"{spec_path}: budget must be a mapping")
    timeout = raw.get("eval_timeout_s", DEFAULT_EVAL_TIMEOUT_S)
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0:
        raise LabError(f"{spec_path}: eval_timeout_s must be a positive integer")

    return AgentSpec(
        name=raw["name"],
        goal=raw["goal"],
        primary_metric=raw.get("primary_metric", criteria[0].metric),
        acceptance=criteria,
        path=agent_dir,
        budget=budget,
        eval_timeout_s=timeout,
    )
