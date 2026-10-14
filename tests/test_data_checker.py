"""The data-checker suite: solvable (reference passes), not already solved (baseline fails), robust."""

import importlib.util
import json
import shutil
from pathlib import Path

from conftest import FIXTURES

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "data-checker"


def load_eval(agent=AGENT):
    spec = importlib.util.spec_from_file_location("data_checker_eval", agent / "evals" / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    """The live suite with a chosen tool, so training the live agent can't change these tests."""
    agent = tmp_path / "data-checker"
    shutil.copytree(AGENT / "evals", agent / "evals", ignore=shutil.ignore_patterns("__pycache__"))
    (agent / "tools").mkdir()
    target = agent / "tools" / "check_dataset.py"
    if isinstance(tool_source, Path):
        shutil.copy(tool_source, target)
    else:
        target.write_text(tool_source, encoding="utf-8")
    return agent


def test_the_reference_solution_passes_every_case(tmp_path):
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "data_checker_reference.py"))
    assert metrics["exact_match"] == 1.0
    assert metrics["f1"] == 1.0
    assert metrics["cases"] >= 40


def test_the_original_baseline_is_far_from_passing(tmp_path):
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "baseline_check_dataset.py"))
    spec = load_spec(AGENT)
    assert metrics["exact_match"] < 0.6
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_a_crashing_or_malformed_checker_scores_without_crashing(tmp_path):
    ev = load_eval()
    crashing = ev.evaluate(
        agent_with(tmp_path / "a", "def check_dataset(text):\n    raise ValueError('x')\n")
    )
    assert crashing["exact_match"] == 0.0
    assert 0.0 <= crashing["f1"] < 1.0
    wrong_type = ev.evaluate(agent_with(tmp_path / "b", "def check_dataset(text):\n    return 5\n"))
    assert wrong_type["exact_match"] == 0.0
    mixed = ev.evaluate(agent_with(tmp_path / "c", "def check_dataset(text):\n    return [1, 'x']\n"))
    assert mixed["exact_match"] == 0.0


def test_f1_rewards_partial_overlap_and_penalises_noise(tmp_path):
    ev = load_eval()
    always_everything = "def check_dataset(text):\n    return ['not_utc', 'not_sorted', 'negative_price']\n"
    noisy = ev.evaluate(agent_with(tmp_path, always_everything))
    assert 0.0 < noisy["f1"] < 0.5
    assert noisy["exact_match"] < 0.1


def test_cases_and_examples_do_not_overlap_and_spec_matches_metrics(tmp_path):
    hidden = {c["csv"] for c in json.loads((AGENT / "evals" / "cases.json").read_text(encoding="utf-8"))}
    shown = {c["csv"] for c in json.loads((AGENT / "dev" / "examples.json").read_text(encoding="utf-8"))}
    assert shown
    assert not hidden & shown
    spec = load_spec(AGENT)
    metrics = load_eval().evaluate(agent_with(tmp_path, FIXTURES / "data_checker_reference.py"))
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)


def test_a_perfect_empty_world_scores_one(tmp_path):
    # When nothing is expected and nothing is found, F1 is 1 rather than 0/0.
    agent = agent_with(tmp_path, "def check_dataset(text):\n    return []\n")
    (agent / "evals" / "cases.json").write_text(
        json.dumps([{"name": "c", "csv": "x", "expected": []}]), encoding="utf-8"
    )
    assert load_eval(agent).evaluate(agent) == {"exact_match": 1.0, "f1": 1.0, "cases": 1.0}
