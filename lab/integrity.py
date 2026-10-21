"""Content hash of an agent's eval suite and the harness behind it, used to detect eval tampering.

The evaluator locks the suite (`lab lock-evals`), which records the hash in the ledger. `lab eval` refuses to
score an agent whose evals/ no longer match the lock, so a builder can't raise its score by editing tests or
scorers.

An `evals/run.py` is often a thin wrapper over a scoring module in `lab/`. Such an agent lists that module in
`evals/HARNESS` (one dotted module name per line, `#` for comments); the lock then also covers the module and
every `lab.*` module it imports, directly or indirectly, so changing how the score is computed also needs a
re-lock, which the ledger records. Agents without a HARNESS file are hashed exactly as before.
"""

from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from lab.errors import IntegrityError

IGNORED_PARTS = {"__pycache__", ".pytest_cache"}
HARNESS_FILE = "HARNESS"
PACKAGE = "lab"


def module_path(root: Path, module: str) -> Path | None:
    """The source file of a dotted `lab` module under `root`, or None when it is not one."""
    base = root.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py"):
        if candidate.is_file():
            return candidate
    return None


def imported_modules(path: Path) -> set[str]:
    """Dotted `lab` module names a source file imports (absolute imports only)."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names if a.name.split(".")[0] == PACKAGE)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and (node.module or "").split(".")[0] == PACKAGE
        ):
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


def harness_files(entries: list[str], root: Path) -> list[Path]:
    """The files of the named modules and of every `lab` module they import, transitively, sorted."""
    seen: dict[str, Path] = {}
    pending = list(entries)
    while pending:
        module = pending.pop()
        if module in seen:
            continue
        path = module_path(root, module)
        if path is None:
            if module in entries:
                raise IntegrityError(
                    f"HARNESS names {module!r}, which is not a module under {root / PACKAGE}"
                )
            continue  # an attribute imported from a module, not a module of its own
        seen[module] = path
        pending.extend(imported_modules(path))
    return sorted(seen.values())


def harness_entries(evals: Path) -> list[str]:
    """The module names listed in evals/HARNESS (empty when the file is absent)."""
    file = evals / HARNESS_FILE
    if not file.is_file():
        return []
    lines = (line.split("#")[0].strip() for line in file.read_text(encoding="utf-8").splitlines())
    return [line for line in lines if line]


def hash_evals(agent_dir: Path, root: Path | None = None) -> str:
    """SHA-256 over every file path and content under evals/, ignoring caches, then over the harness files
    named in evals/HARNESS (see the module docstring). `root` is the repository root (default: two levels
    above the agent folder)."""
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
    base = (root or agent_dir.resolve().parents[1]).resolve()
    for path in harness_files(harness_entries(evals), base):
        digest.update(b"harness:" + path.relative_to(base).as_posix().encode() + b"\0")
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
            f"{agent_dir.name}: evals/ (or the harness it lists in evals/HARNESS) changed since it was "
            f"locked (locked {locked_sha256[:12]}, now {current[:12]}). Only the evaluator may change "
            f"evals; re-lock with `lab lock-evals` if the change is intended."
        )
    return current
