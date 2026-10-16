"""The program-repair suite: solvable, not already solved, fair, robust."""

import importlib.util
import random
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES, agent_with_tool

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "program-repair"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    return agent_with_tool(AGENT, tmp_path, "repair.py", tool_source)


def scored(agent):
    return load(agent / "evals" / "run.py", "pr_eval").evaluate(agent)


@pytest.fixture(scope="module")
def suite():
    run = load(AGENT / "evals" / "run.py", "pr_run")
    programs = load(AGENT / "evals" / "programs.py", "pr_programs")
    return run, run.cases(programs.PROGRAMS)


def test_the_reference_solves_every_case(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "program_repair_reference.py"))
    assert metrics["pass_rate"] == 1.0
    assert metrics["cases"] == 45


def test_the_baseline_repairs_nothing_and_preserves_correct_programs(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_repair.py"))
    spec = load_spec(AGENT)
    assert metrics["repair_rate"] == 0.0
    assert metrics["preserve_rate"] == 1.0
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_every_buggy_case_has_a_failing_example_and_a_failing_hidden_test(suite):
    run, cases = suite
    for case in cases:
        if case["kind"] != "buggy":
            continue
        reference = run.compile_source(case["program"]["ref"])
        buggy = run.compile_source(case["source"])
        failing = [t for t in case["tests"] if not run.same(run.call(reference, t), run.call(buggy, t))]
        shown = [
            e for e in case["examples"] if not run.same(("ok", e["expected"]), run.call(buggy, e["args"]))
        ]
        assert failing, case["program"]["name"]
        assert shown, case["program"]["name"]


def test_hidden_tests_do_not_depend_on_the_examples(suite):
    _, cases = suite
    for case in cases:
        assert len(case["examples"]) == 10
        assert case["tests"]
        lookup = {repr(sorted(e["args"].items())): e["expected"] for e in case["examples"]}
        assert len(lookup) == len(case["examples"])


def test_a_lookup_table_of_the_examples_fails_the_hidden_tests(suite):
    run, cases = suite
    buggy = next(c for c in cases if c["kind"] == "buggy")
    table = {repr(sorted(e["args"].items())): e["expected"] for e in buggy["examples"]}
    source = f"TABLE = {table!r}\n\n\ndef f(**kw):\n    return TABLE[repr(sorted(kw.items()))]\n"
    assert not run.passes(buggy, source)


def test_the_grader_rejects_bad_programs_and_survives_hostile_ones(suite):
    run, cases = suite
    case = cases[0]
    ref = case["program"]["ref"]
    assert run.passes(case, ref)
    assert not run.passes(case, None)
    assert not run.passes(case, "def f(:\n")
    assert not run.passes(case, "x = 1\n")
    assert not run.passes(case, "def f(x):\n    raise ValueError('no')\n")
    assert not run.passes(case, "def f(x):\n    while True:\n        pass\n")


def test_a_crashing_or_malformed_tool_scores_zero_without_crashing(tmp_path):
    raising = "def repair(source, examples):\n    raise ValueError('x')\n"
    assert scored(agent_with(tmp_path / "a", raising))["repair_rate"] == 0.0
    returns_none = scored(agent_with(tmp_path / "b", "def repair(source, examples):\n    return None\n"))
    assert returns_none["pass_rate"] == 0.0


def test_comparison_and_sampling_helpers(suite):
    run, _ = suite
    assert run.same(("ok", 1.0), ("ok", 1.0 + 1e-12))
    assert not run.same(("ok", 1), ("ok", 1.0))
    assert not run.same(("ok", 1), ("error", "ValueError"))
    assert run.same(("error", "ValueError"), ("error", "ValueError"))
    rng = random.Random(0)
    for param in (
        {"name": "a", "type": "float", "min": 0.0, "max": 1.0},
        {"name": "b", "type": "bool"},
        {"name": "c", "type": "str", "min_len": 1, "max_len": 3, "alphabet": "ab"},
    ):
        assert run.sample(param, rng) is not None
    assert run.edges({"name": "a", "type": "float", "min": 0.0, "max": 1.0}, [3]) == []


def test_practice_programs_differ_from_hidden_and_dev_check_runs(capsys):
    hidden = load(AGENT / "evals" / "programs.py", "pr_programs").PROGRAMS
    practice = load(AGENT / "dev" / "practice.py", "pr_practice").PRACTICE
    assert not {p["name"] for p in hidden} & {p["name"] for p in practice}
    load(AGENT / "dev" / "check_repairs.py", "pr_check").main()
    out = capsys.readouterr().out
    assert "triple_sum (buggy)" in out
    assert "smaller (correct): ok" in out


def test_spec_names_metrics_the_suite_returns(tmp_path):
    spec = load_spec(AGENT)
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_repair.py"))
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)
