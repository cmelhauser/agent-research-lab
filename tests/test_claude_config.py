"""The Claude Code config must stay in sync with the guard's roles."""

import json
import re
from pathlib import Path

import yaml

from lab import guard

REPO = Path(__file__).resolve().parents[1]


def frontmatter(path):
    match = re.match(r"^---\n(.*?)\n---\n", path.read_text(), re.DOTALL)
    assert match, f"{path} has no frontmatter"
    return yaml.safe_load(match.group(1))


def test_role_subagents_exist_and_match_guard():
    roles = {"builder", "evaluator", "red-team"}
    assert roles == set(guard.BASH_DENY)
    for role in roles:
        meta = frontmatter(REPO / ".claude" / "agents" / f"{role}.md")
        assert meta["name"] == role
        assert meta["description"]
        assert meta["model"] in {"haiku", "sonnet", "opus"}


def test_hook_runs_guard_on_every_guarded_tool():
    settings = json.loads((REPO / ".claude" / "settings.json").read_text())
    (entry,) = settings["hooks"]["PreToolUse"]
    assert "lab/guard.py" in entry["hooks"][0]["command"]
    assert set(entry["matcher"].split("|")) == guard.WRITE_TOOLS | guard.READ_TOOLS | {"Bash"}


def test_train_skill_uses_existing_commands():
    skill = (REPO / ".claude" / "skills" / "train-agent" / "SKILL.md").read_text()
    assert frontmatter(REPO / ".claude" / "skills" / "train-agent" / "SKILL.md")["name"] == "train-agent"
    for command in ("train start", "train status", "train stop", "check-diff", "eval", "review"):
        assert f"lab {command}" in skill
