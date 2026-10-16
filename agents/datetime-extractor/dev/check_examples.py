"""Score tools/extract.py on the public examples (run from the repo root).

    .venv/bin/python agents/datetime-extractor/dev/check_examples.py

The hidden suite has about 160 other texts built from many more formats, times and time zones, mixed with
distractors. Read the goal in spec.yaml for every kind of date it can contain.
"""

import importlib.util
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def load(path: Path, name: str):
    """Import a module from a file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def f1(predicted: list[str], gold: list[str]) -> float:
    """F1 of the two lists compared as multisets (1.0 when both are empty)."""
    hits = sum((Counter(predicted) & Counter(gold)).values())
    if not predicted and not gold:
        return 1.0
    precision = hits / len(predicted) if predicted else 0.0
    recall = hits / len(gold) if gold else 0.0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def main() -> None:
    """Print the result for each example and the mean F1."""
    extract = load(HERE.parent / "tools" / "extract.py", "tool").extract
    examples = json.loads((HERE / "examples.json").read_text(encoding="utf-8"))
    scores = []
    for item in examples:
        got = extract(item["text"])
        score = f1(got, item["gold"])
        scores.append(score)
        verdict = "ok " if score == 1.0 else "BAD"
        print(f"{verdict} {item['text']!r}: got {sorted(got)} want {sorted(item['gold'])}")
    print(f"mean F1 {sum(scores) / len(scores):.3f} over {len(scores)} examples")


if __name__ == "__main__":
    main()
