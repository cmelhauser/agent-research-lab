"""PreToolUse hook: keeps each training role inside its lane.

Claude Code runs this before every tool call (see .claude/settings.json) and
passes the call as JSON on stdin. Exit 0 allows the call; exit 2 blocks it and
shows stderr to Claude. Calls from subagents carry `agent_type`, which is how
roles are told apart: permission rules can't do that because they apply to
every agent alike.

Roles:
  builder    may write only its agent's tools/, skills/, prompts/, dev/, notes/;
             may not read eval suites, market data (data/), or tests/ (which hold
             reference solutions; builders get development bars from
             lab.research.dev); may not run git or lab state commands.
  evaluator  may write only agents/*/evals/; may not promote, review, or commit.
  red-team   read-only.
  other subagents may not write protected paths. The main session is
  user-supervised and unrestricted.

This is a best-effort tripwire: a determined process can still reach files
through Bash. `lab check-diff` (run after every builder turn) and the eval
hash lock are the backstops.

Stdlib only, so it runs as `python3 lab/guard.py` without the virtualenv.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

BUILDER_WRITABLE = ("tools", "skills", "prompts", "dev", "notes")
WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob"}
PROTECTED_TOP = {"lab", "tests", "scripts", ".claude", ".githooks", ".github", "pyproject.toml", "data"}
PROTECTED_AGENT_PARTS = {"evals", "runs", "ledger.jsonl", "spec.yaml"}

_LAB_STATE = r"\blab\s+(lock-evals|eval|promote|review|train|clone)\b"
_GIT_WRITE = r"\bgit\s+(commit|reset|checkout|restore|push|rebase|merge|stash|clean|rm|mv)\b"
BASH_DENY = {
    "builder": [
        (r"\bgit\b", "builders may not use git (history can reveal eval suites)"),
        (
            r"evals|holdout|ledger\.jsonl|\btests/",
            "builders may not touch evals, holdout data, ledgers, or tests",
        ),
        (
            r"(?<!lab/)(?<![\w.-])data/|read_parquet",
            "builders may not read market data directly; use lab.research.dev.dev_bars",
        ),
        (_LAB_STATE, "builders may not run lab state commands"),
    ],
    "evaluator": [
        (r"\blab\s+(promote|review|train)\b", "evaluators may not promote, review, or train"),
        (_GIT_WRITE, "evaluators may not change git state"),
    ],
    "red-team": [
        (_LAB_STATE, "red-team is read-only"),
        (_GIT_WRITE, "red-team is read-only"),
        (r"(^|[^>&0-9])>{1,2}(?!&)|\b(rm|mv|cp|tee|touch|mkdir|sed\s+-i)\b", "red-team is read-only"),
    ],
}


def relative(path: str, root: str) -> PurePosixPath | None:
    """Path relative to the project root, or None if it is the root or lies outside it."""
    full = Path(os.path.normpath(Path(root) / path))
    try:
        rel = PurePosixPath(full.relative_to(os.path.normpath(root)).as_posix())
    except ValueError:
        return None
    return rel if rel.parts else None


def agent_part(rel: PurePosixPath) -> str | None:
    """For agents/<name>/<part>/..., return <part>."""
    parts = rel.parts
    if len(parts) >= 3 and parts[0] == "agents":
        return parts[2]
    return None


def is_protected(rel: PurePosixPath) -> bool:
    """Harness code, tests, data, and agents' evals/runs/ledger/spec."""
    return rel.parts[0] in PROTECTED_TOP or agent_part(rel) in PROTECTED_AGENT_PARTS


def hidden_from_builder(rel: PurePosixPath) -> bool:
    """Eval suites, market data, holdout data, and tests (reference solutions)."""
    return agent_part(rel) == "evals" or rel.parts[0] in {"tests", "data"} or "holdout" in rel.parts


def builder_may_write(rel: PurePosixPath) -> bool:
    """Only an agent's own tools/, skills/, prompts/, dev/, notes/."""
    return agent_part(rel) in BUILDER_WRITABLE


def _target(tool: str, tool_input: dict) -> str | None:
    if tool in WRITE_TOOLS:
        return tool_input.get("file_path") or tool_input.get("notebook_path")
    if tool == "Read":
        return tool_input.get("file_path")
    return tool_input.get("path")


WRITE_LANES = {
    "builder": (builder_may_write, f"agents/<name>/{{{','.join(BUILDER_WRITABLE)}}}/"),
    "evaluator": (lambda rel: agent_part(rel) == "evals", "agents/<name>/evals/"),
}


def _check_write(role: str, rel: PurePosixPath | None, raw: str) -> str | None:
    if role == "red-team":
        return "red-team is read-only"
    if role in WRITE_LANES:
        allowed, lane = WRITE_LANES[role]
        return None if rel is not None and allowed(rel) else f"{role}s may only write {lane}, not {raw}"
    if rel is not None and is_protected(rel):
        return f"subagent {role!r} may not write protected path {raw}"
    return None


def _check_bash(role: str, command: str) -> str | None:
    for pattern, reason in BASH_DENY.get(role, []):
        if re.search(pattern, command):
            return reason
    return None


def _check_builder_read(tool: str, raw: str | None, root: str) -> str | None:
    if raw is None:
        return f"builders must pass an explicit path to {tool}" if tool == "Grep" else None
    rel = relative(raw, root)
    if rel is not None and hidden_from_builder(rel):
        return f"{raw} is hidden from builders (eval suites, market data, and tests)"
    return None


def decide(event: dict, root: str) -> str | None:
    """Return a reason to block the call, or None to allow it."""
    role = event.get("agent_type")
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input") or {}
    if not role:
        return None  # main session: user-supervised
    if tool == "Bash":
        return _check_bash(role, tool_input.get("command", ""))
    raw = _target(tool, tool_input)
    if tool in WRITE_TOOLS:
        return _check_write(role, relative(raw, root) if raw else None, raw or "<no path>")
    if tool in READ_TOOLS and role == "builder":
        return _check_builder_read(tool, raw, root)
    return None


def main(stdin=None) -> int:
    """Hook entry point. Fails closed: unreadable input blocks the call."""
    try:
        event = json.load(stdin or sys.stdin)
        root = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or str(Path.cwd())
        reason = decide(event, root)
    except Exception as e:  # pylint: disable=broad-exception-caught  # fail closed
        print(f"lab guard error, blocking call: {e!r}", file=sys.stderr)
        return 2
    if reason:
        print(f"Blocked by lab guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
