"""Plan-capped budgets and stopping rules."""

import pytest

from lab.budget import Budget, BudgetTracker
from lab.errors import LabError


def test_spec_can_only_tighten_plan():
    b = Budget.for_spec({"max_parallel": 50, "max_iterations": 3, "min_delta": 0.01}, plan="pro")
    assert (b.max_parallel, b.max_iterations, b.plateau_patience) == (5, 3, 2)
    assert b.min_delta == 0.01


def test_plan_from_env(monkeypatch):
    monkeypatch.setenv("LAB_PLAN", "max20x")
    assert Budget.for_spec({}).max_parallel == 20


@pytest.mark.parametrize(
    ("budget", "plan", "message"),
    [
        ({}, "free", "unknown plan"),
        ({"speed": 1}, "pro", "unknown budget keys"),
        ({"max_parallel": 0}, "pro", "positive integer"),
        ({"max_parallel": True}, "pro", "positive integer"),
        ({"max_iterations": "8"}, "pro", "positive integer"),
    ],
)
def test_invalid_budgets(budget, plan, message):
    with pytest.raises(LabError, match=message):
        Budget.for_spec(budget, plan=plan)


def test_tracker_plateau_and_passed():
    t = BudgetTracker(Budget(max_parallel=1, max_iterations=6, plateau_patience=2))
    assert t.stop_reason() is None
    for s in (0.5, 0.7, 0.7):
        t.record(s)
    assert t.stop_reason() is None
    t.record(0.69)
    assert t.stop_reason() == "plateau"
    assert t.stop_reason(passed=True) == "passed"


def test_tracker_max_iterations():
    t = BudgetTracker(Budget(max_parallel=1, max_iterations=3, plateau_patience=5))
    for s in (0.1, 0.2, 0.3):
        t.record(s)
    assert t.stop_reason() == "max_iterations"


def test_tracker_lower_is_better():
    t = BudgetTracker(Budget(1, 10, 1), higher_is_better=False)
    t.record(0.3)
    t.record(0.2)
    assert t.stop_reason() is None
    t.record(0.25)
    assert t.stop_reason() == "plateau"


def test_a_negative_min_delta_cannot_switch_the_plateau_rule_off():
    assert Budget.for_spec({"min_delta": -1e9}, plan="pro").min_delta == 0.0
