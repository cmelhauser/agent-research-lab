"""Every eval suite that imports the lab's scoring code names it in evals/HARNESS, so the lock covers it."""

import ast
from pathlib import Path

import pytest

from lab import integrity

ROOT = Path(__file__).resolve().parents[1]
SUITES = sorted((ROOT / "agents").glob("*/evals/run.py"))


@pytest.mark.parametrize("run", SUITES, ids=[p.parent.parent.name for p in SUITES])
def test_a_suite_that_imports_the_lab_lists_it_in_harness(run):
    ast.parse(run.read_text(encoding="utf-8"))
    imported = {m for m in integrity.imported_modules(run) if integrity.module_path(ROOT, m)}
    listed = set(integrity.harness_entries(run.parent))
    assert imported <= listed, (
        f"{run.parent.parent.name}: evals/run.py imports {sorted(imported - listed)} without HARNESS"
    )
    for module in listed:
        assert integrity.module_path(ROOT, module), f"HARNESS names {module!r}, which is not a lab module"
