"""The regex-synth suite: solvable, not already solved, fair, robust."""

import importlib.util
import itertools
import random
import re
import shutil
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES, agent_with_tool

from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
AGENT = REPO / "agents" / "regex-synth"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def agent_with(tmp_path, tool_source: Path | str):
    return agent_with_tool(AGENT, tmp_path, "synth.py", tool_source)


def scored(agent):
    return load(agent / "evals" / "run.py", "rs_eval").evaluate(agent)


@pytest.fixture(scope="module")
def suite():
    run = load(AGENT / "evals" / "run.py", "rs_run")
    targets = load(AGENT / "evals" / "targets.py", "rs_targets")
    return run, targets.TARGETS, run.cases(targets.TARGETS)


def test_the_reference_solves_every_case(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "regex_synth_reference.py"))
    assert metrics["solve_rate"] == 1.0
    assert metrics["mean_accuracy"] == 1.0
    assert metrics["cases"] == 54


def test_the_baseline_fails_the_acceptance_criteria(tmp_path):
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_synth.py"))
    spec = load_spec(AGENT)
    assert metrics["solve_rate"] == 0.0
    assert metrics["valid_rate"] == 1.0
    assert not all(c.check(metrics[c.metric]) for c in spec.acceptance)


def test_examples_and_hidden_strings_agree_with_the_reference_pattern(suite):
    run, _, cases = suite
    for case in cases:
        ref = re.compile(run.reference(case["target"]["parts"]))
        assert all(ref.fullmatch(p) for p in case["positives"])
        assert not any(ref.fullmatch(n) for n in case["negatives"])
        assert all(bool(ref.fullmatch(s)) is label for s, label in case["hidden"])
        assert not {s for s, _ in case["hidden"]} & (set(case["positives"]) | set(case["negatives"]))
        assert len(case["hidden"]) >= 150
        assert sum(label for _, label in case["hidden"]) >= 50


def test_targets_avoid_adjacent_runs_of_one_kind_and_are_named_once(suite):
    _, targets, _ = suite
    assert len({t["name"] for t in targets}) == len(targets)
    for target in targets:
        kinds = [p[1] if p[0] == "cls" else None for p in target["parts"]]
        assert all(a is None or a != b for a, b in itertools.pairwise(kinds)), target["name"]


def test_a_pattern_listing_the_examples_fails_the_hidden_strings(suite):
    run, _, cases = suite
    case = cases[0]
    listing = "|".join(re.escape(p) for p in case["positives"])
    assert run.accuracy(case, listing) < 1.0


def test_the_grader_rejects_unusable_patterns_and_survives_hostile_ones(suite):
    run, _, cases = suite
    case = cases[0]
    assert run.accuracy(case, run.reference(case["target"]["parts"])) == 1.0
    assert run.accuracy(case, None) is None
    assert run.accuracy(case, "") is None
    assert run.accuracy(case, "(") is None
    assert run.accuracy(case, "a" * 301) is None
    catastrophic = {"hidden": [("a" * 40 + "!", False), ("aaa", True)]}
    assert run.accuracy(catastrophic, "^(a+)+$") == 0.5


def test_a_crashing_or_malformed_tool_scores_zero_without_crashing(tmp_path):
    raising = "def synth(positives, negatives):\n    raise ValueError('x')\n"
    metrics = scored(agent_with(tmp_path / "a", raising))
    assert metrics["solve_rate"] == 0.0
    assert metrics["valid_rate"] == 0.0
    returns_int = scored(agent_with(tmp_path / "b", "def synth(positives, negatives):\n    return 7\n"))
    assert returns_int["mean_accuracy"] == 0.0


def test_a_slow_tool_is_cut_off():
    run = load(AGENT / "evals" / "run.py", "rs_slow")
    with pytest.raises(run.SlowError):
        run.timed(0.05, lambda: [None for _ in iter(int, 1)])


def test_generation_helpers(suite):
    run, _, _ = suite
    rng = random.Random(0)
    parts = [("cls", "l", 2, 4), ("alt", "-_"), ("cls", "d", 1, 1)]
    assert len(run.member(parts, rng, "min")) == 4
    assert len(run.member(parts, rng, "max")) == 6
    assert "_" in run.member(parts, rng, None, 1)
    assert run.extremes(parts, rng)
    assert run.mutate("a", rng)
    assert run.mutate("ab", rng)


def test_practice_languages_differ_from_hidden_and_dev_check_runs(capsys):
    hidden = load(AGENT / "evals" / "targets.py", "rs_targets2").TARGETS
    practice = load(AGENT / "dev" / "practice.py", "rs_practice").PRACTICE
    assert not {t["name"] for t in hidden} & {t["name"] for t in practice}
    load(AGENT / "dev" / "check_synth.py", "rs_check").main()
    out = capsys.readouterr().out
    assert "lane:" in out
    assert "slug:" in out


def test_dev_check_scores_the_reference_correct(tmp_path, capsys):
    agent = agent_with(tmp_path, FIXTURES / "regex_synth_reference.py")
    shutil.copytree(AGENT / "dev", agent / "dev", ignore=shutil.ignore_patterns("__pycache__"))
    load(agent / "dev" / "check_synth.py", "rs_check2").main()
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 3
    assert all(line.endswith("ok") for line in lines), lines


def test_spec_names_metrics_the_suite_returns(tmp_path):
    spec = load_spec(AGENT)
    metrics = scored(agent_with(tmp_path, FIXTURES / "baseline_synth.py"))
    assert spec.primary_metric in metrics
    assert {c.metric for c in spec.acceptance} <= set(metrics)
