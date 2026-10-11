"""Shared fixtures: a throwaway lab root containing a frozen copy of the hello-agent toy."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from lab.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("LAB_PLAN", "LAB_ENV", "LAB_ACTOR", "CLAUDE_CODE_REMOTE"):
        monkeypatch.delenv(var, raising=False)
    # Git hooks export GIT_INDEX_FILE, GIT_DIR, etc. (`git commit -a` points
    # GIT_INDEX_FILE at a temporary index). If the scratch repos in these tests
    # inherited them, they would rewrite the real repository's index.
    for var in [v for v in os.environ if v.startswith("GIT_")]:
        monkeypatch.delenv(var)


@pytest.fixture
def lab_root(tmp_path):
    # The frozen fixture, not the live agents/hello-agent: training the live
    # agent must never change what these tests expect.
    shutil.copytree(
        FIXTURES / "hello-agent",
        tmp_path / "agents" / "hello-agent",
        ignore=shutil.ignore_patterns("__pycache__", "README.md"),
    )
    return tmp_path


@pytest.fixture
def agent_dir(lab_root):
    return lab_root / "agents" / "hello-agent"


def git(cwd, *args):
    """Run git with a fixed identity and no signing, so tests work anywhere."""
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Lab Test",
            "-c",
            "user.email=lab@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def git_lab(lab_root):
    """lab_root as a git repository with everything committed."""
    git(lab_root, "init", "-q")
    git(lab_root, "add", "-A")
    git(lab_root, "commit", "-q", "-m", "init")
    return lab_root


def fix_agent(agent_dir):
    """Stand in for a builder: replace the toy tool with a correct one."""
    shutil.copy(FIXTURES / "fixed_words_to_number.py", agent_dir / "tools" / "words_to_number.py")


def lab(root, *args):
    return main(["--root", str(root), *args])
