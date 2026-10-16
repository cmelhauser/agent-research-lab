"""The ledger-auditor suite: solvable, not already solved, fair to real ledgers, robust."""

import importlib.util
import json
from pathlib import Path

from conftest import FIXTURES, agent_with_tool

from lab.ledger import TRANSITIONS
from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "ledger-auditor"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    return agent_with_tool(AGENT, tmp_path, "audit_ledger.py", tool_source)


def scored(agent):
    return load(agent / "evals" / "run.py", "la_eval").evaluate(agent)


def test_the_reference_solution_passes_every_case(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "ledger_auditor_reference.py"))
    assert metrics["exact_match"] == 1.0
    assert metrics["f1"] == 1.0
    assert metrics["cases"] >= 40


def test_the_original_baseline_is_far_from_passing(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_audit_ledger.py"))
    spec = load_spec(AGENT)
    assert metrics["exact_match"] < 0.6
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_a_crashing_or_malformed_auditor_scores_without_crashing(tmp_path):
    source = "def audit_ledger(text):\n    raise ValueError('x')\n"
    assert scored(agent_with(tmp_path / "a", source))["exact_match"] == 0.0
    assert scored(agent_with(tmp_path / "b", "def audit_ledger(text):\n    return 5\n"))["exact_match"] == 0.0
    assert (
        scored(agent_with(tmp_path / "c", "def audit_ledger(text):\n    return [1]\n"))["exact_match"] == 0.0
    )


def test_the_real_ledgers_in_the_repo_pass_the_reference():
    reference = load(FIXTURES / "ledger_auditor_reference.py", "la_ref")
    ledgers = sorted((REPO / "agents").glob("*/ledger.jsonl"))
    assert len(ledgers) >= 5
    for path in ledgers:
        assert reference.audit_ledger(path.read_text(encoding="utf-8")) == [], path


def test_transition_table_matches_the_labs():
    reference = load(FIXTURES / "ledger_auditor_reference.py", "la_ref")
    assert reference.TRANSITIONS == TRANSITIONS


def test_cases_and_examples_do_not_overlap_and_spec_matches_metrics(tmp_path):
    hidden = {c["ledger"] for c in json.loads((AGENT / "evals" / "cases.json").read_text(encoding="utf-8"))}
    shown = {c["ledger"] for c in json.loads((AGENT / "dev" / "examples.json").read_text(encoding="utf-8"))}
    assert shown
    assert not hidden & shown
    spec = load_spec(AGENT)
    metrics = scored(agent_with(tmp_path, FIXTURES / "ledger_auditor_reference.py"))
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)


def test_the_reference_flags_each_documented_fault():
    reference = load(FIXTURES / "ledger_auditor_reference.py", "la_ref")
    codes = {
        code for case in json.loads((AGENT / "evals" / "cases.json").read_text()) for code in case["expected"]
    }
    for code in ("bad_json", "missing_field", "unknown_type", "not_chronological", "missing_registration"):
        assert code in codes
    assert reference.audit_ledger("") == []
