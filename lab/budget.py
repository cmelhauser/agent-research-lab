"""Training budgets, capped by the Claude plan tier (set with LAB_PLAN, default "pro")."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from lab.errors import LabError

PLAN_LIMITS = {
    "pro": {"max_parallel": 5, "max_iterations": 8, "plateau_patience": 2},
    "max5x": {"max_parallel": 10, "max_iterations": 20, "plateau_patience": 3},
    "max20x": {"max_parallel": 20, "max_iterations": 40, "plateau_patience": 4},
}


@dataclass(frozen=True)
class Budget:
    """Limits for one training run."""

    max_parallel: int
    max_iterations: int
    plateau_patience: int
    min_delta: float = 1e-9

    @classmethod
    def for_spec(cls, spec_budget: dict, plan: str | None = None) -> Budget:
        """Spec values may tighten the plan limits, never loosen them."""
        plan = plan or os.environ.get("LAB_PLAN", "pro")
        if plan not in PLAN_LIMITS:
            raise LabError(f"unknown plan {plan!r}; expected one of {sorted(PLAN_LIMITS)}")
        unknown = set(spec_budget) - set(PLAN_LIMITS[plan]) - {"min_delta"}
        if unknown:
            raise LabError(f"unknown budget keys {sorted(unknown)}")
        values = {}
        for key, cap in PLAN_LIMITS[plan].items():
            value = spec_budget.get(key, cap)
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                raise LabError(f"budget {key} must be a positive integer, got {value!r}")
            values[key] = min(value, cap)
        return cls(
            **values, min_delta=max(float(spec_budget.get("min_delta", 1e-9)), 0.0)
        )  # a negative one would end the plateau rule


@dataclass
class BudgetTracker:
    """Records the primary metric each round and says when training should stop."""

    budget: Budget
    higher_is_better: bool = True
    scores: list[float] = field(default_factory=list)

    def record(self, score: float) -> None:
        """Add one round's primary-metric score."""
        self.scores.append(score if self.higher_is_better else -score)

    def stop_reason(self, passed: bool = False) -> str | None:
        """Why training should stop now, or None to keep going."""
        if passed:
            return "passed"
        if len(self.scores) >= self.budget.max_iterations:
            return "max_iterations"
        patience = self.budget.plateau_patience
        if len(self.scores) > patience:
            best_before = max(self.scores[:-patience])
            if max(self.scores[-patience:]) <= best_before + self.budget.min_delta:
                return "plateau"
        return None
