"""Isolated eval execution, metric validation, and git SHAs."""

import json
import os
import sys

import pytest
from conftest import git

from lab import _eval_worker
from lab.errors import LabError
from lab.evals import collect_metrics, git_sha, validate_metrics


def write_run(agent_dir, body):
    (agent_dir / "evals" / "run.py").write_text(body)


def test_collect_metrics(agent_dir):
    assert collect_metrics(agent_dir, timeout_s=60) == {"accuracy": 0.6, "cases": 10.0}


def test_eval_may_print_to_stdout(agent_dir):
    write_run(agent_dir, "def evaluate(d):\n    print('noise')\n    return {'x': 1}\n")
    assert collect_metrics(agent_dir, 60) == {"x": 1.0}


def test_missing_run_py(agent_dir):
    (agent_dir / "evals" / "run.py").unlink()
    with pytest.raises(LabError, match="every agent needs one"):
        collect_metrics(agent_dir, 60)


def test_evaluate_raises(agent_dir):
    write_run(agent_dir, "def evaluate(d):\n    raise RuntimeError('boom')\n")
    with pytest.raises(LabError, match="RuntimeError: boom"):
        collect_metrics(agent_dir, 60)


def test_eval_process_dies(agent_dir):
    write_run(agent_dir, "import os\nos._exit(3)\n")
    with pytest.raises(LabError, match=r"died \(exit 3\)"):
        collect_metrics(agent_dir, 60)


def test_eval_timeout(agent_dir):
    write_run(agent_dir, "import time\ntime.sleep(30)\n")
    with pytest.raises(LabError, match="timed out after 1s"):
        collect_metrics(agent_dir, timeout_s=1)


@pytest.mark.parametrize(
    ("metrics", "message"),
    [
        ([1], "must return a dict"),
        ({"a": True}, "must be a number"),
        ({"a": "1"}, "must be a number"),
        ({"a": float("nan")}, "not finite"),
        ({"a": float("inf")}, "not finite"),
    ],
)
def test_validate_metrics_rejects(metrics, message):
    with pytest.raises(LabError, match=message):
        validate_metrics(metrics)


def test_validate_metrics_coerces():
    assert validate_metrics({"n": 3}) == {"n": 3.0}


def test_worker_in_process(agent_dir, tmp_path, monkeypatch):
    out = tmp_path / "result.json"
    monkeypatch.setattr(sys, "argv", ["worker", str(agent_dir), str(out)])
    assert _eval_worker.main() == 0
    assert json.loads(out.read_text()) == {"ok": True, "metrics": {"accuracy": 0.6, "cases": 10}}

    write_run(agent_dir, "def evaluate(d):\n    raise KeyError('k')\n")
    _eval_worker.main()
    result = json.loads(out.read_text())
    assert not result["ok"]
    assert "KeyError" in result["error"]
    # A metric that is not JSON (here a set) is reported as a failure, not a dead worker.
    write_run(agent_dir, "def evaluate(d):\n    return {'x': {1, 2}}\n")
    _eval_worker.main()
    result = json.loads(out.read_text())
    assert not result["ok"]
    assert "TypeError" in result["error"]


def test_git_sha_outside_repo(agent_dir):
    assert git_sha(agent_dir) is None


def test_git_sha_ignores_run_records(git_lab):
    agent_dir = git_lab / "agents" / "hello-agent"
    clean = git_sha(agent_dir)
    assert clean
    assert not clean.endswith("-dirty")

    (agent_dir / "runs").mkdir()
    (agent_dir / "runs" / "x-eval.json").write_text("{}")
    (agent_dir / "ledger.jsonl").write_text("{}\n")
    assert git_sha(agent_dir) == clean

    (agent_dir / "tools" / "words_to_number.py").write_text("changed = True\n")
    assert git_sha(agent_dir) == f"{clean}-dirty"
    git(git_lab, "commit", "-qam", "change")
    assert not git_sha(agent_dir).endswith("-dirty")


def test_tests_never_see_git_hook_environment():
    # Regression: a pre-commit run once let scratch repos write the real index.
    assert not [v for v in os.environ if v.startswith("GIT_")]
