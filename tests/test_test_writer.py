"""The test-writer suite: solvable (reference passes), not already solved (baseline fails), fair, robust."""

import copy
import importlib.util
import random
from pathlib import Path

import pytest
from conftest import FIXTURES, agent_with_tool

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "test-writer"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    return agent_with_tool(AGENT, tmp_path, "write_tests.py", tool_source)


def scored(agent):
    return load(agent / "evals" / "run.py", "tw_eval").evaluate(agent)


def test_the_reference_passes_the_bar_but_not_perfectly(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "test_writer_reference.py"))
    spec = load_spec(AGENT)
    assert all(c.check(metrics[c.metric]) for c in spec.acceptance)
    assert metrics["validity"] == 1.0
    assert metrics["mutation_score"] < 1.0  # headroom: the reference leaves a few variants alive
    assert metrics["functions"] == 14


def test_the_original_baseline_is_far_from_passing(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_write_tests.py"))
    assert metrics["mutation_score"] < 0.5
    assert metrics["validity"] == 1.0


def test_no_hidden_mutant_is_equivalent_to_its_reference():
    run = load(AGENT / "evals" / "run.py", "tw_run")
    hidden = load(AGENT / "evals" / "functions.py", "tw_functions").FUNCTIONS
    rng = random.Random(3)

    def sample(p):
        kind = p["type"]
        if kind == "int":
            return rng.randint(p["min"], p["max"])
        if kind == "float":
            return rng.uniform(p["min"], p["max"])
        if kind == "bool":
            return rng.random() < 0.5
        if kind == "str":
            return "".join(rng.choice(p["alphabet"]) for _ in range(rng.randint(p["min_len"], p["max_len"])))
        return [rng.randint(p["min"], p["max"]) for _ in range(rng.randint(p["min_len"], p["max_len"]))]

    for entry in hidden:
        spec = entry["spec"]
        cases = []
        while len(cases) < 6000:
            case = {p["name"]: sample(p) for p in spec["params"]}
            if run.is_valid(spec, case):
                cases.append(case)
        reference = run.compile_function(entry["ref"])
        for number, source in enumerate(entry["mutants"]):
            assert run.killed(reference, run.compile_function(source), cases), (spec["name"], number)


def test_practice_functions_are_not_the_hidden_ones():
    hidden = load(AGENT / "evals" / "functions.py", "tw_functions").FUNCTIONS
    practice = load(AGENT / "dev" / "functions.py", "tw_practice").PRACTICE
    assert not {e["spec"]["name"] for e in hidden} & {e["spec"]["name"] for e in practice}


def test_validity_rules():
    is_valid = load(AGENT / "evals" / "run.py", "tw_run").is_valid
    spec = {
        "params": [
            {"name": "n", "type": "int", "min": 0, "max": 5},
            {"name": "x", "type": "float", "min": 0.0, "max": 1.0},
            {"name": "flag", "type": "bool"},
            {"name": "mode", "type": "choice", "choices": ["a", "b"]},
            {"name": "s", "type": "str", "min_len": 1, "max_len": 3, "alphabet": "ab"},
            {"name": "xs", "type": "int_list", "min_len": 0, "max_len": 2, "min": 0, "max": 9},
        ],
        "constraints": ["n >= len(xs)"],
    }
    good = {"n": 2, "x": 0.5, "flag": True, "mode": "a", "s": "ab", "xs": [1, 2]}
    assert is_valid(spec, good)
    assert is_valid(spec, {**good, "x": 1})
    bad_cases = [
        {**good, "n": 6},
        {**good, "n": True},
        {**good, "n": 2.0},
        {**good, "x": float("nan")},
        {**good, "x": 1.5},
        {**good, "flag": 1},
        {**good, "mode": "c"},
        {**good, "s": ""},
        {**good, "s": "abc"},
        {**good, "s": "ax"},
        {**good, "xs": [1, 2, 3]},
        {**good, "xs": [10]},
        {**good, "xs": (1,)},
        {**good, "n": 1},  # violates the constraint
        {**good, "extra": 1},
        {k: v for k, v in good.items() if k != "s"},
        "not a dict",
    ]
    for case in bad_cases:
        assert not is_valid(spec, case), case
    broken = {**spec, "constraints": ["undefined_name > 0"]}
    assert not is_valid(broken, good)


def test_outcomes_and_comparisons():
    run = load(AGENT / "evals" / "run.py", "tw_run")
    assert run.outcome(lambda x: x + 1, {"x": 1}) == ("ok", 2)
    assert run.outcome(lambda x: 1 / x, {"x": 0}) == ("error", "ZeroDivisionError")
    assert run.same(("ok", 1.0), ("ok", 1.0 + 1e-12))
    assert not run.same(("ok", 1), ("ok", 1.0))
    assert not run.same(("ok", "1"), ("ok", 1))
    assert not run.same(("ok", 1), ("error", "ValueError"))
    assert run.same(("error", "ValueError"), ("error", "ValueError"))


def test_a_crashing_or_malformed_tool_scores_without_crashing(tmp_path):
    crashing = scored(
        agent_with(tmp_path / "a", "def write_tests(spec, budget):\n    raise ValueError('x')\n")
    )
    assert crashing["mutation_score"] == 0.0
    assert crashing["validity"] == 0.0
    wrong = scored(agent_with(tmp_path / "b", "def write_tests(spec, budget):\n    return 5\n"))
    assert wrong["mutation_score"] == 0.0
    junk = scored(
        agent_with(tmp_path / "c", "def write_tests(spec, budget):\n    return [{'nope': 1}] * 100\n")
    )
    assert junk["validity"] == 0.0
    assert junk["mutation_score"] == 0.0


def test_only_the_first_budget_inputs_count(tmp_path):
    source = (FIXTURES / "test_writer_reference.py").read_text(encoding="utf-8")
    greedy = source.replace("return (head + rest)[:budget]", "return (head + rest)[:budget] * 3")
    metrics = scored(agent_with(tmp_path / "g", greedy))
    honest = scored(agent_with(tmp_path / "h", FIXTURES / "test_writer_reference.py"))
    assert metrics == honest


def test_dev_check_runs_on_the_baseline(capsys):
    check = load(AGENT / "dev" / "check.py", "tw_check")
    check.main()
    out = capsys.readouterr().out
    assert "abs_diff" in out
    assert "shipping_cost" in out
    assert "first_repeated" in out


def test_dev_check_validity_rules_match_the_graders():
    check = load(AGENT / "dev" / "check.py", "tw_check")
    run = load(AGENT / "evals" / "run.py", "tw_run")
    spec = copy.deepcopy(load(AGENT / "dev" / "functions.py", "tw_practice").PRACTICE[1]["spec"])
    for case in (
        {"weight": 1.0, "express": True},
        {"weight": 31.0, "express": True},
        {"weight": 1.0},
        {"weight": 1.0, "express": 1},
        {"weight": float("inf"), "express": False},
    ):
        assert check.is_valid(spec, case) == run.is_valid(spec, case), case


@pytest.mark.parametrize("which", ["spec", "ref"])
def test_spec_and_metrics_agree(tmp_path, which):
    spec = load_spec(AGENT)
    metrics = scored(agent_with(tmp_path, FIXTURES / "test_writer_reference.py"))
    if which == "spec":
        assert spec.primary_metric in metrics
    else:
        assert {c.metric for c in spec.acceptance} <= set(metrics)
