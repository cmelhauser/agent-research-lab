"""Eval suite for data-checker: issue codes found in point-in-time CSV datasets.

cases.json holds hidden inputs (clean datasets, single-issue and multi-issue mutations, odd formats)
and the expected sorted issue codes.
"""

import contextlib
import importlib.util
import json
from pathlib import Path


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Exact-match rate over cases and micro-averaged F1 over individual issue codes."""
    path = agent_dir / "tools" / "check_dataset.py"
    spec = importlib.util.spec_from_file_location("data_checker_tool", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    cases = json.loads((Path(__file__).parent / "cases.json").read_text(encoding="utf-8"))
    exact = true_pos = false_pos = false_neg = 0
    for case in cases:
        got = None
        with contextlib.suppress(Exception):  # a crashing checker simply fails the case
            got = tool.check_dataset(case["csv"])
        want = case["expected"]
        found = set(got) if isinstance(got, list) and all(isinstance(c, str) for c in got) else set()
        exact += isinstance(got, list) and got == want
        true_pos += len(found & set(want))
        false_pos += len(found - set(want))
        false_neg += len(set(want) - found)
    denominator = 2 * true_pos + false_pos + false_neg
    return {
        "exact_match": exact / len(cases),
        "f1": 1.0 if denominator == 0 else 2 * true_pos / denominator,
        "cases": float(len(cases)),
    }
