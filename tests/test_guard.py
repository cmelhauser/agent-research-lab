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


@pytest.mark.parametrize(
    ("role", "tool", "tool_input", "allowed"),
    [
        # A search rooted at the repository, `agents/`, or above would sweep in every hidden suite.
        ("builder", "Grep", {"pattern": "x", "path": "."}, False),
        ("builder", "Grep", {"pattern": "x", "path": ""}, False),
        ("builder", "Grep", {"pattern": "x", "path": "/repo"}, False),
        ("builder", "Grep", {"pattern": "x", "path": "agents"}, False),
        ("builder", "Grep", {"pattern": "x", "path": "agents/a"}, False),
        ("builder", "Grep", {"pattern": "x", "path": ".."}, False),
        ("builder", "Grep", {"pattern": "x", "path": "/repo/docs"}, True),
        ("builder", "Grep", {"pattern": "x", "path": "/repo/lab"}, True),
        ("builder", "Glob", {"pattern": "agents/*/evals/*"}, False),
        ("builder", "Glob", {"pattern": "/repo/tests/**/*.py"}, False),
        ("builder", "Glob", {"pattern": "**/*.py", "path": "/repo"}, False),
        ("builder", "Glob", {"pattern": "*.py", "path": "/repo/agents/a/tools"}, True),
        # Case folding (macOS volumes are case-insensitive) and other checkouts.
        ("builder", "Read", {"file_path": "/repo/agents/a/EVALS/run.py"}, False),
        ("builder", "Read", {"file_path": "/repo/Agents/a/evals/run.py"}, False),
        ("builder", "Read", {"file_path": "/repo/TESTS/x.py"}, False),
        ("builder", "Read", {"file_path": "/other/checkout/agents/a/evals/run.py"}, False),
        ("builder", "Read", {"file_path": "/other/data/holdout/x.parquet"}, False),
        ("general-purpose", "Write", {"file_path": "/repo/LAB/guard.py"}, False),
        ("general-purpose", "Write", {"file_path": "/repo/CLAUDE.md"}, False),
        ("general-purpose", "Write", {"file_path": "/repo/.gitattributes"}, False),
        ("general-purpose", "Write", {"file_path": "/repo/docs/research/holdout-records.jsonl"}, False),
        ("general-purpose", "Write", {"file_path": "/repo/docs/research/notes.md"}, True),
        # State commands in their other spellings.
        ("builder", "Bash", {"command": "lab --root . eval a"}, False),
        (
            "builder",
            "Bash",
            {"command": "python -c \"from lab.cli import main; main(['promote','a'])\""},
            False,
        ),
        ("builder", "Bash", {"command": "cat agents/a/ev*/run.py"}, False),
        ("builder", "Bash", {"command": "ln -s .. agents/a/tools/up"}, False),
        ("builder", "Bash", {"command": 'python -c "import pyarrow.parquet"'}, False),
        ("evaluator", "Bash", {"command": "lab --root . review a --verdict pass --note x"}, False),
        ("evaluator", "Bash", {"command": "lab --root . lock-evals a"}, True),
        ("evaluator", "Bash", {"command": "git -C . commit -m x"}, False),
        ("evaluator", "Bash", {"command": "git -c user.name=x commit -m x"}, False),
        ("evaluator", "Bash", {"command": "git log --oneline"}, True),
        ("evaluator", "Bash", {"command": "python -c 'from lab.ledger import Ledger'"}, False),
        # Red-team stays read-only through every redirect spelling.
        ("red-team", "Bash", {"command": "echo x 1>f"}, False),
        ("red-team", "Bash", {"command": "echo x 2>f"}, False),
        ("red-team", "Bash", {"command": "echo x &>f"}, False),
        ("red-team", "Bash", {"command": "ls nothing 2>/dev/null"}, True),
        ("red-team", "Bash", {"command": "git diff a..b 2>&1 | head"}, True),
        ("red-team", "Bash", {"command": "ln -s a b"}, False),
        ("red-team", "Bash", {"command": "python -c 'from lab.cli import main'"}, False),
        # No subagent changes the harness, the guard or its settings through the shell.
        ("general-purpose", "Bash", {"command": "rm lab/guard.py"}, False),
        ("general-purpose", "Bash", {"command": "echo x >> lab/cli.py"}, False),
        ("general-purpose", "Bash", {"command": "sed -i '' s/a/b/ agents/a/spec.yaml"}, False),
        ("general-purpose", "Bash", {"command": "mv .claude/settings.json /tmp/x"}, False),
        ("builder", "Bash", {"command": "cp x paper/swarm/decisions.jsonl"}, False),
        ("general-purpose", "Bash", {"command": "ls lab && cat lab/guard.py"}, True),
        ("general-purpose", "Bash", {"command": "cp notes.md docs/notes.md"}, True),
    ],
)
def test_guard_review_cases(role, tool, tool_input, allowed):
    assert (call(role, tool, **tool_input) is None) == allowed, call(role, tool, **tool_input)


def test_a_link_inside_the_lane_does_not_widen_it(tmp_path):
    (tmp_path / "agents" / "a" / "tools").mkdir(parents=True)
    (tmp_path / "agents" / "a" / "evals").mkdir()
    (tmp_path / "agents" / "a" / "tools" / "up").symlink_to(tmp_path / "agents" / "a")
    event = {
        "agent_type": "builder",
        "tool_name": "Read",
        "tool_input": {"file_path": str(tmp_path / "agents" / "a" / "tools" / "up" / "evals" / "run.py")},
    }
    assert "hidden" in guard.decide(event, str(tmp_path))
    event |= {
        "tool_name": "Write",
        "tool_input": {"file_path": str(tmp_path / "agents/a/tools/up/spec.yaml")},
    }
    assert guard.decide(event, str(tmp_path)) is not None  # the link resolves to the agent folder, not tools/
