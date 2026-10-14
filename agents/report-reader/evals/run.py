"""Eval suite for report-reader: structured reading of lab markdown reports.

cases.json holds hidden inputs (real lab reports plus adversarial formats) and expected outputs.
"""

import contextlib
import importlib.util
import json
import math
from pathlib import Path


def same(expected, actual) -> bool:
    """Strict structural equality: types matter (bool, int, float, str, None); floats compare closely."""
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected is actual
    if isinstance(expected, float):
        return isinstance(actual, float) and (
            expected == actual or math.isclose(expected, actual, rel_tol=1e-9, abs_tol=1e-12)
        )
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and expected.keys() == actual.keys()
            and all(same(expected[k], actual[k]) for k in expected)
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(expected) == len(actual)
            and all(same(e, a) for e, a in zip(expected, actual, strict=True))
        )
    return type(expected) is type(actual) and expected == actual


def cell_hits(expected: dict, actual) -> tuple[int, int]:
    """Matching table cells and total expected cells for one case."""
    total = hits = 0
    got_tables = actual.get("tables") if isinstance(actual, dict) else None
    for t, table in enumerate(expected["tables"]):
        got = got_tables[t] if isinstance(got_tables, list) and t < len(got_tables) else {}
        got_rows = got.get("rows") if isinstance(got, dict) else None
        for r, row in enumerate(table["rows"]):
            got_row = got_rows[r] if isinstance(got_rows, list) and r < len(got_rows) else []
            for c, cell in enumerate(row):
                total += 1
                hits += isinstance(got_row, list) and c < len(got_row) and same(cell, got_row[c])
    return hits, total


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Exact-match rate over cases and per-cell accuracy over every expected table cell."""
    path = agent_dir / "tools" / "read_report.py"
    spec = importlib.util.spec_from_file_location("report_reader_tool", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    cases = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
    exact = hits = total = 0
    for case in cases:
        actual = None
        with contextlib.suppress(Exception):  # a crashing reader simply fails the case
            actual = tool.read_report(case["text"])
        exact += same(case["expected"], actual)
        h, n = cell_hits(case["expected"], actual)
        hits, total = hits + h, total + n
    return {"exact_match": exact / len(cases), "cell_accuracy": hits / total, "cases": float(len(cases))}
