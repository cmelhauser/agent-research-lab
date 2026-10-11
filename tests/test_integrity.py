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
