"""The promoted order guard that the pilot loads in production passes its own suite.

This is one deliberate exception to 'the lab's tests never use the live agent': `lab paper orders` and
`lab paper execute` load `agents/rules-guard-v2/tools/guard.py` to check real orders, so a retrain that
regresses it (or an uncommitted edit) must fail CI rather than reach the account.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "agents" / "rules-guard-v2"


def test_the_live_guard_scores_perfectly_on_the_locked_suite():
    spec = importlib.util.spec_from_file_location("rules_guard_v2_suite_live", AGENT / "evals" / "run.py")
    suite = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(suite)
    metrics = suite.evaluate(AGENT)
    assert metrics["unsafe_allows"] == 0.0
    assert metrics["crashes"] == 0.0
    assert metrics["reason_accuracy"] == 1.0
    assert metrics["odd_reason_accuracy"] == 1.0
