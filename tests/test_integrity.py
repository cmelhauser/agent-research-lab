"""Eval-suite hashing and tamper detection."""

import pytest

from lab.errors import IntegrityError
from lab.integrity import hash_evals, verify_evals


def test_hash_ignores_caches(agent_dir):
    before = hash_evals(agent_dir)
    (agent_dir / "evals" / "__pycache__").mkdir()
    (agent_dir / "evals" / "__pycache__" / "run.cpython.pyc").write_bytes(b"x")
    (agent_dir / "evals" / "stray.pyc").write_bytes(b"x")
    assert hash_evals(agent_dir) == before


def test_hash_detects_edits_and_renames(agent_dir):
    before = hash_evals(agent_dir)
    cases = agent_dir / "evals" / "cases.json"
    cases.write_text("[]")
    edited = hash_evals(agent_dir)
    assert edited != before
    cases.rename(agent_dir / "evals" / "other.json")
    assert hash_evals(agent_dir) != edited


def test_missing_evals_dir(tmp_path):
    with pytest.raises(IntegrityError, match="needs an evals/"):
        hash_evals(tmp_path)


def test_verify(agent_dir):
    sha = hash_evals(agent_dir)
    assert verify_evals(agent_dir, sha) == sha
    with pytest.raises(IntegrityError, match="not locked"):
        verify_evals(agent_dir, None)
    with pytest.raises(IntegrityError, match="changed since it was locked"):
        verify_evals(agent_dir, "0" * 64)


def harness_repo(tmp_path):
    """A repository with an agent whose evals/HARNESS lists lab.score, which imports other lab modules."""
    (tmp_path / "lab").mkdir()
    (tmp_path / "lab" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "lab" / "score.py").write_text(
        "import os\nimport lab.deep\nimport lab.leaf\nfrom lab import sibling\nfrom lab.util import helper\n",
        encoding="utf-8",
    )
    (tmp_path / "lab" / "deep.py").write_text("from lab.leaf import x\n", encoding="utf-8")
    (tmp_path / "lab" / "leaf.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "lab" / "sibling.py").write_text("y = 2\n", encoding="utf-8")
    (tmp_path / "lab" / "util.py").write_text("def helper():\n    return 3\n", encoding="utf-8")
    (tmp_path / "lab" / "unrelated.py").write_text("z = 4\n", encoding="utf-8")
    agent = tmp_path / "agents" / "x"
    (agent / "evals").mkdir(parents=True)
    (agent / "evals" / "run.py").write_text("def evaluate(d):\n    return {}\n", encoding="utf-8")
    return agent


def test_an_agent_without_a_harness_file_is_hashed_as_before(tmp_path):
    agent = harness_repo(tmp_path)
    plain = hash_evals(agent)
    (tmp_path / "lab" / "score.py").write_text("changed = True\n", encoding="utf-8")
    assert hash_evals(agent) == plain  # the harness is not listed, so it is not part of the lock


def test_the_lock_covers_the_listed_module_and_everything_it_imports(tmp_path):
    agent = harness_repo(tmp_path)
    (agent / "evals" / "HARNESS").write_text("# the scoring module\nlab.score\n\n", encoding="utf-8")
    locked = hash_evals(agent)
    assert locked != hash_evals_without_harness(agent)
    for name in ("score", "deep", "leaf", "sibling", "util"):  # direct, indirect and from-imports
        path = tmp_path / "lab" / f"{name}.py"
        original = path.read_text(encoding="utf-8")
        path.write_text(original + "# edit\n", encoding="utf-8")
        assert hash_evals(agent) != locked, name
        path.write_text(original, encoding="utf-8")
        assert hash_evals(agent) == locked
    (tmp_path / "lab" / "unrelated.py").write_text("z = 5\n", encoding="utf-8")
    assert hash_evals(agent) == locked  # a module it never imports is not part of the lock
    with pytest.raises(IntegrityError, match="harness it lists"):
        verify_evals(agent, "0" * 64)


def hash_evals_without_harness(agent):
    (agent / "evals" / "HARNESS").rename(agent / "evals" / "HARNESS.off")
    try:
        return hash_evals(agent)
    finally:
        (agent / "evals" / "HARNESS.off").rename(agent / "evals" / "HARNESS")


def test_a_harness_entry_must_be_a_module_and_handles_packages(tmp_path):
    agent = harness_repo(tmp_path)
    (agent / "evals" / "HARNESS").write_text("lab.nothing_here\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="not a module"):
        hash_evals(agent)
    (tmp_path / "lab" / "pkg").mkdir()
    (tmp_path / "lab" / "pkg" / "__init__.py").write_text("from lab.leaf import x\n", encoding="utf-8")
    (agent / "evals" / "HARNESS").write_text("lab.pkg\n", encoding="utf-8")
    first = hash_evals(agent)
    (tmp_path / "lab" / "leaf.py").write_text("x = 9\n", encoding="utf-8")
    assert hash_evals(agent) != first
