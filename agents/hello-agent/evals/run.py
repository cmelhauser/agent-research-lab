"""Eval suite for hello-agent: accuracy on held cases."""

import contextlib
import importlib.util
import json
from pathlib import Path


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Fraction of cases.json converted correctly."""
    path = agent_dir / "tools" / "words_to_number.py"
    spec = importlib.util.spec_from_file_location("hello_agent_tool", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)

    cases = json.loads((Path(__file__).parent / "cases.json").read_text())
    correct = 0
    for text, expected in cases:
        with contextlib.suppress(Exception):
            correct += tool.words_to_number(text) == expected
    return {"accuracy": correct / len(cases), "cases": float(len(cases))}
