"""The datetime-extractor suite: solvable, not already solved, fair, robust."""

import importlib.util
import json
import random
import shutil
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pytest
from conftest import FIXTURES, agent_with_tool

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "datetime-extractor"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    return agent_with_tool(AGENT, tmp_path, "extract.py", tool_source)


def scored(agent):
    return load(agent / "evals" / "run.py", "de_eval").evaluate(agent)


@pytest.fixture(scope="module")
def run():
    return load(AGENT / "evals" / "run.py", "de_run")


@pytest.fixture(scope="module")
def reference():
    return load(FIXTURES / "datetime_reference.py", "de_reference")


def test_the_reference_solves_every_hidden_text(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "datetime_reference.py"))
    assert metrics["f1"] == 1.0
    assert metrics["exact_match"] == 1.0
    assert metrics["cases"] == 160


def test_the_baseline_fails_the_acceptance_criteria(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_extract.py"))
    spec = load_spec(AGENT)
    assert 0.0 < metrics["f1"] < 0.3
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_the_suite_is_deterministic_and_covers_every_family_and_distractor(run):
    first, second = run.cases(), run.cases()
    assert first == second
    kinds = Counter(c["kind"] for c in first)
    assert kinds == {"dates": 112, "distractors": 20, "mixed": 28}
    assert all(c["gold"] == [] for c in first if c["kind"] == "distractors")
    golds = [g for c in first for g in c["gold"]]
    assert any("T" in g and ("+" in g or "-0" in g[10:]) for g in golds)  # times with zones
    assert any(len(g) == 10 for g in golds)
    assert any(g[:4] < "2000" for g in golds)  # two-digit years in the 1900s
    assert sum(1 for c in first if len(c["gold"]) == 3) > 5


def test_every_gold_value_is_a_valid_normalised_value(run):
    for case in run.cases():
        for gold in case["gold"]:
            try:
                datetime.fromisoformat(gold)
            except ValueError:
                pytest.fail(f"gold value {gold!r} in case {case['id']!r} is not a real date or time")


def test_the_public_examples_are_solved_by_the_reference_and_do_not_overlap_the_hidden_texts(run, reference):
    examples = json.loads((AGENT / "dev" / "examples.json").read_text(encoding="utf-8"))
    hidden = {c["text"] for c in run.cases()}
    for item in examples:
        assert sorted(reference.extract(item["text"])) == sorted(item["gold"]), item["text"]
        assert item["text"] not in hidden


def test_scoring_handles_empty_lists_duplicates_and_partial_answers(run):
    assert run.score_text([], []) == (1.0, 1.0, 1.0, True)
    assert run.score_text(["a"], []) == (0.0, 1.0, 0.0, False)  # an invented date
    assert run.score_text([], ["a"]) == (0.0, 0.0, 0.0, False)  # a missed date
    p, r, f, exact = run.score_text(["a", "b", "x"], ["a", "b"])
    assert (round(p, 3), r, round(f, 3), exact) == (0.667, 1.0, 0.8, False)
    assert run.score_text(["a", "a"], ["a"])[3] is False  # a duplicate is not free
    assert run.score_text(["b", "a"], ["a", "b"])[3] is True  # order does not matter


def test_a_crashing_slow_or_malformed_tool_scores_zero_without_crashing(tmp_path, run):
    raising = "def extract(text):\n    raise ValueError('x')\n"
    empty_share = 20 / 160  # texts with nothing to find are answered correctly by an empty list
    assert scored(agent_with(tmp_path / "a", raising))["exact_match"] == empty_share
    assert (
        scored(agent_with(tmp_path / "b", "def extract(text):\n    return 5\n"))["exact_match"] == empty_share
    )
    assert scored(agent_with(tmp_path / "c", "def extract(text):\n    return [1, 2]\n"))["f1"] == empty_share
    slow = "def extract(text):\n    while True:\n        pass\n"
    assert run.call(load_function(slow), "anything") == []


def load_function(source):
    namespace: dict = {}
    exec(source, namespace)  # pylint: disable=exec-used  # a deliberately hostile test double
    return namespace["extract"]


def test_generation_helpers_render_what_they_claim(run):
    rng = random.Random(0)
    assert run.ordinal(1) == "1st"
    assert run.ordinal(22) == "22nd"
    assert run.ordinal(13) == "13th"
    assert run.ordinal(3) == "3rd"
    assert run.pad(3, rng) in {"03", "3"}
    month_names = {run.month_name(date(2024, 9, 3), rng) for _ in range(60)}
    assert {"September", "Sep", "Sept", "Sep.", "Sept."} <= month_names


def test_practice_script_runs_and_the_baseline_scores_part_of_it(capsys, tmp_path):
    agent = agent_with(tmp_path, FIXTURES / "baseline_extract.py")
    shutil.copytree(AGENT / "dev", agent / "dev", ignore=shutil.ignore_patterns("__pycache__"))
    load(agent / "dev" / "check_examples.py", "de_check").main()
    out = capsys.readouterr().out
    assert "mean F1" in out
    assert "BAD" in out
    assert "ok " in out


def test_spec_names_metrics_the_suite_returns(tmp_path):
    spec = load_spec(AGENT)
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_extract.py"))
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)
