"""Role guard: what builders, evaluators, red-team, and other subagents may do."""

import io
import json

import pytest

from lab import guard

ROOT = "/repo"


def call(role, tool, **tool_input):
    event = {"tool_name": tool, "tool_input": tool_input, "cwd": ROOT}
    if role:
        event["agent_type"] = role
    return guard.decide(event, ROOT)


@pytest.mark.parametrize(
    ("role", "tool", "tool_input", "allowed"),
    [
        # Main session is unrestricted.
        (None, "Edit", {"file_path": "/repo/agents/a/evals/run.py"}, True),
        (None, "Bash", {"command": "git commit -m x"}, True),
        # Builder writes: only its lanes.
        ("builder", "Edit", {"file_path": "/repo/agents/a/tools/x.py"}, True),
        ("builder", "Write", {"file_path": "agents/a/skills/s/SKILL.md"}, True),
        ("builder", "NotebookEdit", {"notebook_path": "agents/a/notes/n.ipynb"}, True),
        ("builder", "Edit", {"file_path": "/repo/agents/a/evals/run.py"}, False),
        ("builder", "Edit", {"file_path": "/repo/agents/a/spec.yaml"}, False),
        ("builder", "Edit", {"file_path": "/repo/agents/a/tools/../evals/x"}, False),
        ("builder", "Write", {"file_path": "/repo/lab/cli.py"}, False),
        ("builder", "Write", {"file_path": "/etc/passwd"}, False),
        ("builder", "Write", {}, False),
        # Builder reads: no evals, tests, or holdout data.
        ("builder", "Read", {"file_path": "/repo/agents/a/evals/cases.json"}, False),
        ("builder", "Read", {"file_path": "/repo/tests/fixtures/fixed.py"}, False),
        ("builder", "Read", {"file_path": "/repo/data/holdout/btc.parquet"}, False),
        ("builder", "Read", {"file_path": "/repo/data/coinbase/candles/BTC-USD/3600.parquet"}, False),
        ("builder", "Read", {"file_path": "/repo/lab/data/store.py"}, True),
        ("builder", "Read", {"file_path": "/repo/agents/a/runs/r.json"}, True),
        ("builder", "Read", {"file_path": "/etc/hosts"}, True),
        ("builder", "Read", {}, True),
        ("builder", "Grep", {"pattern": "x"}, False),
        ("builder", "Grep", {"pattern": "x", "path": "/repo/agents/a/tools"}, True),
        ("builder", "Grep", {"pattern": "x", "path": "/repo/agents/a/evals"}, False),
        ("builder", "Glob", {"pattern": "**/*.py"}, True),
        ("builder", "WebFetch", {"url": "https://example.com"}, True),
        # Builder shell: no git, no protected paths, no lab state changes.
        ("builder", "Bash", {"command": "python agents/a/tools/x.py"}, True),
        ("builder", "Bash", {"command": "git log -p"}, False),
        ("builder", "Bash", {"command": "cat agents/a/evals/run.py"}, False),
        ("builder", "Bash", {"command": "ls tests/fixtures"}, False),
        ("builder", "Bash", {"command": ".venv/bin/lab eval a"}, False),
        ("builder", "Bash", {"command": "ls data/binance"}, False),
        ("builder", "Bash", {"command": "ls /Users/x/repo/data/"}, False),
        ("builder", "Bash", {"command": "python -c \"import pandas as pd; pd.read_parquet('x')\""}, False),
        ("builder", "Bash", {"command": "cat lab/data/store.py"}, True),
        ("builder", "Bash", {"command": "ls metadata/"}, True),
        ("builder", "Bash", {"command": ".venv/bin/python -c 'from lab.research.dev import dev_bars'"}, True),
        ("builder", "Bash", {}, True),
        # Evaluator: writes evals only; can lock but not promote or commit.
        ("evaluator", "Edit", {"file_path": "/repo/agents/a/evals/cases.json"}, True),
        ("evaluator", "Edit", {"file_path": "/repo/agents/a/tools/x.py"}, False),
        ("evaluator", "Write", {}, False),
        ("evaluator", "Bash", {"command": "lab lock-evals a"}, True),
        ("evaluator", "Bash", {"command": "lab promote a --note x"}, False),
        ("evaluator", "Bash", {"command": "git commit -m x"}, False),
        ("evaluator", "Read", {"file_path": "/repo/tests/x.py"}, True),
        # Red-team: read-only.
        ("red-team", "Write", {"file_path": "/repo/notes.md"}, False),
        ("red-team", "Read", {"file_path": "/repo/agents/a/evals/cases.json"}, True),
        ("red-team", "Bash", {"command": "git diff abc..HEAD 2>&1"}, True),
        ("red-team", "Bash", {"command": "echo x > f"}, False),
        ("red-team", "Bash", {"command": "rm -rf agents"}, False),
        ("red-team", "Bash", {"command": "lab eval a"}, False),
        # Other subagents: anything but protected paths.
        ("general-purpose", "Edit", {"file_path": "/repo/lab/cli.py"}, False),
        ("general-purpose", "Edit", {"file_path": "/repo/agents/a/ledger.jsonl"}, False),
        ("general-purpose", "Edit", {"file_path": "/repo/README.md"}, True),
        ("general-purpose", "Edit", {"file_path": "/tmp/scratch.txt"}, True),
        ("general-purpose", "Edit", {"file_path": "/repo"}, True),
        ("general-purpose", "Bash", {"command": "git commit -m x"}, True),
    ],
)
def test_decide(role, tool, tool_input, allowed):
    assert (call(role, tool, **tool_input) is None) is allowed


def test_relative():
    assert str(guard.relative("agents/a/x", ROOT)) == "agents/a/x"
    assert guard.relative("/repo", ROOT) is None
    assert guard.relative("../outside", ROOT) is None


def run_main(event, monkeypatch, project_dir=None):
    if project_dir:
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", project_dir)
    else:
        monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    return guard.main(io.StringIO(json.dumps(event) if isinstance(event, dict) else event))


def test_main_blocks_with_reason(monkeypatch, capsys):
    event = {"agent_type": "builder", "tool_name": "Read", "tool_input": {"file_path": "/p/tests/x"}}
    assert run_main(event, monkeypatch, project_dir="/p") == 2
    assert "hidden from builders" in capsys.readouterr().err


def test_main_allows(monkeypatch):
    event = {
        "agent_type": "builder",
        "tool_name": "Read",
        "tool_input": {"file_path": "tests/x"},
        "cwd": "/p",
    }
    assert run_main({**event, "tool_input": {"file_path": "/p/agents/a/tools/x"}}, monkeypatch) == 0
    # Without CLAUDE_PROJECT_DIR or cwd, the process's cwd is the root.
    assert run_main({"tool_name": "Read", "tool_input": {}}, monkeypatch) == 0


def test_main_fails_closed(monkeypatch, capsys):
    assert run_main("{not json", monkeypatch) == 2
    assert "blocking call" in capsys.readouterr().err
