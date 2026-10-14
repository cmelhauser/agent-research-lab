"""The report-reader suite: solvable (reference passes), not already solved (baseline fails), robust."""

import importlib.util
import json
import math
import shutil
from pathlib import Path

import pytest
from conftest import FIXTURES

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "report-reader"


def load_eval():
    spec = importlib.util.spec_from_file_location("report_reader_eval", AGENT / "evals" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    """The live suite with a chosen tool, so training the live agent can't change these tests."""
    agent = tmp_path / "report-reader"
    shutil.copytree(AGENT / "evals", agent / "evals", ignore=shutil.ignore_patterns("__pycache__"))
    (agent / "tools").mkdir()
    if isinstance(tool_source, Path):
        shutil.copy(tool_source, agent / "tools" / "read_report.py")
    else:
        (agent / "tools" / "read_report.py").write_text(tool_source, encoding="utf-8")
    return agent


def test_the_reference_solution_passes_every_case(tmp_path):
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "report_reader_reference.py"))
    assert metrics["exact_match"] == 1.0
    assert metrics["cell_accuracy"] == 1.0
    assert metrics["cases"] >= 30


def test_the_original_baseline_is_far_from_passing(tmp_path):
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "baseline_read_report.py"))
    spec = load_spec(AGENT)
    assert metrics["exact_match"] < 0.5
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_a_crashing_or_wrong_reader_scores_zero_without_crashing(tmp_path):
    ev = load_eval()
    crashing = ev.evaluate(agent_with(tmp_path / "a", "def read_report(text):\n    raise ValueError('x')\n"))
    assert crashing == {"exact_match": 0.0, "cell_accuracy": 0.0, "cases": crashing["cases"]}
    nonsense = ev.evaluate(agent_with(tmp_path / "b", "def read_report(text):\n    return 5\n"))
    assert nonsense["exact_match"] == 0.0


def test_comparison_is_strict_about_types_and_floats():
    same = load_eval().same
    assert same(1.0, 1.0 + 1e-12)
    assert not same(1.0, 1)
    assert not same(1, True)
    assert not same(True, 1)
    assert same(float("inf"), float("inf"))
    assert not same(float("inf"), 1e308)
    assert same({"a": [1, "x", None]}, {"a": [1, "x", None]})
    assert not same({"a": 1}, {"a": 1, "b": 2})
    assert not same([1, 2], [1])
    assert not same("1", 1)
    assert same(math.pi, math.pi)


def test_cell_hits_counts_partial_credit():
    hits = load_eval().cell_hits
    expected = {"tables": [{"columns": ["a", "b"], "rows": [[1, "x"], [2, "y"]]}]}
    assert hits(expected, expected) == (4, 4)
    assert hits(expected, {"tables": [{"rows": [[1, "x"], [9]]}]}) == (2, 4)
    assert hits(expected, {"tables": "bad"}) == (0, 4)
    assert hits(expected, None) == (0, 4)


def test_cases_and_examples_do_not_overlap():
    hidden = {c["text"] for c in json.loads((AGENT / "evals" / "cases.json").read_text(encoding="utf-8"))}
    shown = {c["text"] for c in json.loads((AGENT / "dev" / "examples.json").read_text(encoding="utf-8"))}
    assert shown
    assert not hidden & shown


def test_spec_names_metrics_the_suite_returns(tmp_path):
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "report_reader_reference.py"))
    spec = load_spec(AGENT)
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)


@pytest.mark.parametrize("name", ["real:onchain-confirmation.md"])
def test_real_reports_are_among_the_cases(name):
    names = {c["name"] for c in json.loads((AGENT / "evals" / "cases.json").read_text(encoding="utf-8"))}
    assert name in names
