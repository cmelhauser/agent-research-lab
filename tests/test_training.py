"""Training-run progress, stop decisions, and builder diff checks."""

import pytest
from conftest import git

from lab.errors import LabError
from lab.ledger import Ledger
from lab.spec import AgentSpec, Criterion, load_spec
from lab.training import changed_paths, diff_violations, higher_is_better, train_status

BUDGET = {"max_parallel": 1, "max_iterations": 4, "plateau_patience": 2, "min_delta": 0.0}


def spec_with(op, primary="loss"):
    return AgentSpec("a", "g", primary, [Criterion("loss", op, 1.0)], path=None)


def test_higher_is_better():
    assert higher_is_better(spec_with(">="))
    assert not higher_is_better(spec_with("<="))
    assert not higher_is_better(spec_with("<"))
    assert higher_is_better(spec_with("<=", primary="other"))


def start(ledger):
    ledger.append("train_started", run_id="r1", base_sha="abc", budget=BUDGET)


def test_train_status_requires_run(agent_dir):
    with pytest.raises(LabError, match="no training run"):
        train_status(load_spec(agent_dir), Ledger(agent_dir).state())


def test_train_status_counts_only_this_run(agent_dir):
    ledger = Ledger(agent_dir)
    ledger.append("eval", trial=1, passed=False, primary=0.9)  # before the run
    start(ledger)
    spec = load_spec(agent_dir)
    status = train_status(spec, ledger.state())
    assert status["rounds"] == 0
    assert status["stop_reason"] is None

    for score in (0.6, None, 0.6):
        ledger.append("eval", passed=False, primary=score)
    status = train_status(spec, ledger.state())
    assert status["scores"] == [0.6, None, 0.6]
    assert status["stop_reason"] == "plateau"

    ledger.append("eval", passed=True, primary=1.0)
    assert train_status(spec, ledger.state())["stop_reason"] == "passed"


def test_train_status_lower_is_better(agent_dir):
    (agent_dir / "spec.yaml").write_text(
        "name: hello-agent\ngoal: g\nacceptance:\n  - {metric: loss, op: '<=', threshold: 0.1}\n"
    )
    ledger = Ledger(agent_dir)
    start(ledger)
    for score in (0.5, None, 0.4):
        ledger.append("eval", passed=False, primary=score)
    assert train_status(load_spec(agent_dir), ledger.state())["stop_reason"] is None


def test_changed_paths_and_violations(git_lab):
    agent = git_lab / "agents" / "hello-agent"
    assert not changed_paths(git_lab)
    (agent / "tools" / "words_to_number.py").write_text("x = 1\n")
    (agent / "notes").mkdir(exist_ok=True)
    (agent / "notes" / "plan.md").write_text("idea\n")
    assert diff_violations(git_lab, "hello-agent") == []
    assert sorted(diff_violations(git_lab, "other-agent")) == [
        "agents/hello-agent/notes/plan.md",
        "agents/hello-agent/tools/words_to_number.py",
    ]

    git(git_lab, "mv", "agents/hello-agent/evals/cases.json", "agents/hello-agent/tools/cases.json")
    violations = diff_violations(git_lab, "hello-agent")
    assert "agents/hello-agent/evals/cases.json" in violations
    assert "agents/hello-agent/tools/cases.json" not in violations


def test_lab_records_are_not_builder_violations(git_lab):
    """A run appends to the ledger before `check-diff` audits the round."""
    agent = git_lab / "agents" / "hello-agent"
    (agent / "ledger.jsonl").write_text('{"type": "train_started"}\n')
    (agent / "runs").mkdir(exist_ok=True)
    (agent / "runs" / "scorecard.json").write_text("{}\n")
    assert diff_violations(git_lab, "hello-agent") == []
    # Only for the agent being trained; another agent's records are off-limits.
    assert sorted(diff_violations(git_lab, "other-agent")) == [
        "agents/hello-agent/ledger.jsonl",
        "agents/hello-agent/runs/scorecard.json",
    ]


def test_changed_paths_outside_git(tmp_path):
    with pytest.raises(LabError, match="not a git repository"):
        changed_paths(tmp_path)
