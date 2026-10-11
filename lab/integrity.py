"""Content hash of an agent's eval suite, used to detect eval tampering.

The evaluator locks the suite (`lab lock-evals`), which records the hash in
the ledger. `lab eval` refuses to score an agent whose evals/ no longer match
the lock, so a builder can't raise its score by editing tests or scorers.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from lab.errors import IntegrityError

IGNORED_PARTS = {"__pycache__", ".pytest_cache"}


def hash_evals(agent_dir: Path) -> str:
    """SHA-256 over every file path and content under evals/, ignoring caches."""
    evals = agent_dir / "evals"
    if not evals.is_dir():
        raise IntegrityError(f"{evals} not found; every agent needs an evals/ directory")
    digest = hashlib.sha256()
    for path in sorted(p for p in evals.rglob("*") if p.is_file()):
        rel = path.relative_to(evals)
        if IGNORED_PARTS.intersection(rel.parts) or path.suffix == ".pyc":
            continue
        digest.update(rel.as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def verify_evals(agent_dir: Path, locked_sha256: str | None) -> str:
    """Return the current hash, or raise if it doesn't match the lock."""
    current = hash_evals(agent_dir)
    if locked_sha256 is None:
        raise IntegrityError(
            f"{agent_dir.name}: eval suite is not locked; the evaluator must run "
            f"`lab lock-evals {agent_dir.name}` first"
        )
    if current != locked_sha256:
        raise IntegrityError(
            f"{agent_dir.name}: evals/ changed since it was locked "
            f"(locked {locked_sha256[:12]}, now {current[:12]}). Only the evaluator may "
            f"change evals; re-lock with `lab lock-evals` if the change is intended."
        )
    return current
