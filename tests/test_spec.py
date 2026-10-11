"""Spec loading and validation."""

import pytest

from lab.errors import LabError
from lab.spec import DEFAULT_EVAL_TIMEOUT_S, Criterion, load_spec

VALID = """\
name: hello-agent
goal: test
acceptance:
  - {metric: accuracy, op: ">=", threshold: 1}
"""


def write(agent_dir, text):
    (agent_dir / "spec.yaml").write_text(text)


def test_criterion():
    c = Criterion("sharpe", ">=", 1.0)
    assert c.check(1.0)
    assert not c.check(0.9)
    assert not c.check(None)
    assert str(c) == "sharpe >= 1.0"


def test_loads_repo_agent(agent_dir):
    spec = load_spec(agent_dir)
    assert spec.name == "hello-agent"
    assert spec.primary_metric == "accuracy"
    assert spec.path == agent_dir


def test_defaults(agent_dir):
    write(agent_dir, VALID)
    spec = load_spec(agent_dir)
    assert spec.primary_metric == "accuracy"
    assert not spec.budget
    assert spec.eval_timeout_s == DEFAULT_EVAL_TIMEOUT_S


def test_missing_spec(tmp_path):
    with pytest.raises(LabError, match=r"missing spec\.yaml"):
        load_spec(tmp_path)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("name: [unclosed", "invalid YAML"),
        ("- a list", "mapping at the top level"),
        (VALID + "surprise: 1\n", "unknown keys"),
        (VALID.replace("hello-agent", "other"), "does not match"),
        (VALID.replace("goal: test", "goal: ''"), "goal is required"),
        (VALID.replace('op: ">=", ', ""), "needs metric, op"),
        (VALID.replace("threshold: 1", "threshold: abc"), "needs metric, op"),
        (VALID.replace('">="', '"~"'), "unknown op"),
        (VALID.replace("threshold: 1", "threshold: .inf"), "must be finite"),
        ("name: hello-agent\ngoal: test\nacceptance: []\n", "at least one acceptance"),
        (VALID + "budget: [1]\n", "budget must be a mapping"),
        (VALID + "eval_timeout_s: 0\n", "positive integer"),
        (VALID + "eval_timeout_s: true\n", "positive integer"),
        (VALID + "eval_timeout_s: soon\n", "positive integer"),
    ],
)
def test_invalid_specs(agent_dir, text, message):
    write(agent_dir, text)
    with pytest.raises(LabError, match=message):
        load_spec(agent_dir)
