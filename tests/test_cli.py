"""End-to-end CLI behaviour: lock, eval, clone, promote, status."""

import json

import pytest
from conftest import fix_agent, git, lab

from lab import cli
from lab.cli import EXIT_ERROR, EXIT_NOT_PASSED, EXIT_OK
from lab.ledger import Ledger


def test_eval_requires_lock(lab_root, capsys):
    assert lab(lab_root, "eval", "hello-agent") == EXIT_ERROR
    assert "not locked" in capsys.readouterr().err


def test_unknown_agent(lab_root, capsys):
    assert lab(lab_root, "eval", "nobody") == EXIT_ERROR
    assert "missing spec.yaml" in capsys.readouterr().err


def test_lock_evals(lab_root, capsys):
    assert lab(lab_root, "lock-evals", "hello-agent") == EXIT_OK
    assert lab(lab_root, "lock-evals", "hello-agent") == EXIT_OK
    assert "already locked" in capsys.readouterr().out


def test_relock_after_trials_warns(agent_dir, lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    lab(lab_root, "eval", "hello-agent")
    (agent_dir / "evals" / "cases.json").write_text('[["one", 1]]')
    assert lab(lab_root, "lock-evals", "hello-agent", "--note", "smaller suite") == EXIT_OK
    assert "already has 1 trials" in capsys.readouterr().out


def test_eval_fail_then_pass(agent_dir, lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    assert lab(lab_root, "eval", "hello-agent") == EXIT_NOT_PASSED
    assert Ledger(agent_dir).state().status == "draft"

    fix_agent(agent_dir)
    assert lab(lab_root, "eval", "hello-agent") == EXIT_OK
    state = Ledger(agent_dir).state()
    assert state.status == "candidate"
    assert state.trial_count == 2
    assert state.latest_eval["trial"] == 2
    scorecard = json.loads((agent_dir / state.latest_eval["scorecard"]).read_text())
    assert scorecard["passed"]
    assert scorecard["evals_sha256"] == state.evals_sha256

    # A further passing eval keeps the agent a candidate.
    assert lab(lab_root, "eval", "hello-agent") == EXIT_OK
    assert "PASSED (trial 3)" in capsys.readouterr().out


def test_eval_detects_tampering(agent_dir, lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    (agent_dir / "evals" / "cases.json").write_text('[["one", 1]]')
    assert lab(lab_root, "eval", "hello-agent") == EXIT_ERROR
    assert "changed since it was locked" in capsys.readouterr().err
    assert Ledger(agent_dir).state().trial_count == 0


def test_retired_agent_cannot_eval(agent_dir, lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    Ledger(agent_dir).set_status("retired")
    assert lab(lab_root, "eval", "hello-agent") == EXIT_ERROR
    assert "retired" in capsys.readouterr().err


def test_clone_inherits_lock_and_lineage(lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    lab(lab_root, "eval", "hello-agent")
    assert lab(lab_root, "clone", "hello-agent", "hello-clone", "--goal", "variant") == EXIT_OK
    clone_dir = lab_root / "agents" / "hello-clone"
    state = Ledger(clone_dir).state()
    assert state.parent == "hello-agent"
    assert state.trial_count == 0
    assert state.evals_sha256 == Ledger(lab_root / "agents" / "hello-agent").state().evals_sha256
    assert not (clone_dir / "runs").exists()
    assert lab(lab_root, "eval", "hello-clone") == EXIT_NOT_PASSED

    lab(lab_root, "list")
    out = capsys.readouterr().out
    assert "hello-clone" in out
    assert "(from hello-agent)" in out


def test_clone_of_unlocked_agent_stays_unlocked(lab_root):
    assert lab(lab_root, "clone", "hello-agent", "copy") == EXIT_OK
    assert Ledger(lab_root / "agents" / "copy").state().evals_sha256 is None


def test_clone_refuses_existing(lab_root, capsys):
    assert lab(lab_root, "clone", "hello-agent", "hello-agent") == EXIT_ERROR
    assert "already exists" in capsys.readouterr().err


def test_promote_guards(agent_dir, git_lab, capsys):
    root = git_lab
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # no eval yet
    lab(root, "lock-evals", "hello-agent")
    lab(root, "eval", "hello-agent")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # failed eval

    fix_agent(agent_dir)
    lab(root, "eval", "hello-agent")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # uncommitted code
    assert "uncommitted" in capsys.readouterr().err

    git(root, "add", "-A")
    git(root, "commit", "-qm", "fix")
    lab(root, "eval", "hello-agent")
    (agent_dir / "evals" / "cases.json").write_text('[["one", 1]]')
    lab(root, "lock-evals", "hello-agent")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # re-locked since
    assert "re-locked" in capsys.readouterr().err

    git(root, "add", "-A")
    git(root, "commit", "-qm", "new suite")
    lab(root, "eval", "hello-agent")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # no review
    assert "red-team review of trial 4" in capsys.readouterr().err
    lab(root, "review", "hello-agent", "--verdict", "fail", "--note", "hardcoded cases")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # failed review
    lab(root, "review", "hello-agent", "--verdict", "pass", "--note", "general solution")
    lab(root, "eval", "hello-agent")
    assert lab(root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR  # review is for an older trial

    lab(root, "review", "hello-agent", "--verdict", "pass", "--note", "general solution")
    assert lab(root, "promote", "hello-agent", "--note", "reviewed transcripts") == EXIT_OK
    assert Ledger(agent_dir).state().status == "promoted"


def test_promote_outside_git(agent_dir, lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    fix_agent(agent_dir)
    lab(lab_root, "eval", "hello-agent")
    assert lab(lab_root, "promote", "hello-agent", "--note", "x") == EXIT_ERROR
    assert "uncommitted" in capsys.readouterr().err


def test_status(lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    capsys.readouterr()
    assert lab(lab_root, "status", "hello-agent") == EXIT_OK
    status = json.loads(capsys.readouterr().out)
    assert status["status"] == "draft"
    assert status["budget"]["max_iterations"] == 4
    assert status["trials"] == 0
    assert status["latest_eval"] is None


def test_run_exits_with_code(lab_root, monkeypatch):
    monkeypatch.setattr("sys.argv", ["lab", "--root", str(lab_root), "list"])
    with pytest.raises(SystemExit) as exc:
        cli.run()
    assert exc.value.code == EXIT_OK


def test_review_needs_an_eval(lab_root, capsys):
    assert lab(lab_root, "review", "hello-agent", "--verdict", "pass", "--note", "x") == EXIT_ERROR
    assert "nothing to review" in capsys.readouterr().err


def test_retire_is_final_and_recorded(lab_root, capsys):
    assert lab(lab_root, "retire", "hello-agent", "--note", "superseded") == EXIT_OK
    assert "retired" in capsys.readouterr().out
    state = Ledger(lab_root / "agents" / "hello-agent").state()
    assert state.status == "retired"
    assert lab(lab_root, "retire", "hello-agent", "--note", "again") == EXIT_ERROR
    assert "cannot go from retired" in capsys.readouterr().err
    assert lab(lab_root, "eval", "hello-agent") == EXIT_ERROR
    assert "is retired" in capsys.readouterr().err


def test_check_diff(agent_dir, git_lab, capsys):
    assert lab(git_lab, "check-diff", "hello-agent") == EXIT_OK
    fix_agent(agent_dir)
    assert lab(git_lab, "check-diff", "hello-agent") == EXIT_OK
    (agent_dir / "evals" / "cases.json").write_text("[]")
    assert lab(git_lab, "check-diff", "hello-agent") == EXIT_NOT_PASSED
    assert "agents/hello-agent/evals/cases.json" in capsys.readouterr().out


def test_train_start_preconditions(agent_dir, git_lab, capsys):
    assert lab(git_lab, "train", "start", "hello-agent") == EXIT_ERROR
    assert "lock the eval suite" in capsys.readouterr().err

    lab(git_lab, "lock-evals", "hello-agent")
    fix_agent(agent_dir)
    assert lab(git_lab, "train", "start", "hello-agent") == EXIT_ERROR
    assert "commit the agent" in capsys.readouterr().err


def test_train_start_outside_git(lab_root, capsys):
    lab(lab_root, "lock-evals", "hello-agent")
    assert lab(lab_root, "train", "start", "hello-agent") == EXIT_ERROR
    assert "git state: None" in capsys.readouterr().err


def test_training_run(agent_dir, git_lab, capsys):
    root = git_lab
    lab(root, "lock-evals", "hello-agent")
    assert lab(root, "train", "status", "hello-agent") == EXIT_ERROR
    capsys.readouterr()
    assert lab(root, "train", "start", "hello-agent") == EXIT_OK
    started = json.loads(capsys.readouterr().out)
    assert started["budget"]["max_iterations"] == 4
    assert Ledger(agent_dir).state().status == "training"
    assert lab(root, "train", "start", "hello-agent") == EXIT_ERROR  # already open
    assert "still open" in capsys.readouterr().err

    assert lab(root, "eval", "hello-agent") == EXIT_NOT_PASSED  # round 1
    fix_agent(agent_dir)
    assert lab(root, "eval", "hello-agent") == EXIT_OK  # round 2
    capsys.readouterr()
    assert lab(root, "train", "status", "hello-agent") == EXIT_OK
    status = json.loads(capsys.readouterr().out)
    assert status["rounds"] == 2
    assert status["scores"] == [0.6, 1.0]
    assert status["stop_reason"] == "passed"
    assert status["run_id"] == started["run_id"]

    assert lab(root, "train", "stop", "hello-agent", "--reason", "passed") == EXIT_OK
    state = Ledger(agent_dir).state()
    assert state.train_run is None
    assert state.status == "candidate"

    capsys.readouterr()
    lab(root, "status", "hello-agent")
    assert json.loads(capsys.readouterr().out)["training_run"] is None


def test_an_unexpected_crash_is_an_error_not_an_ordinary_failed_eval(lab_root, monkeypatch, capsys):
    def explode(_root, _args):
        raise KeyError("ts")

    monkeypatch.setattr(cli, "cmd_list", explode)
    assert lab(lab_root, "list") == EXIT_ERROR  # 2, never the 1 that callers treat as "did not pass"
    err = capsys.readouterr().err
    assert "unexpected KeyError" in err
    assert "Traceback" in err
