"""Edge cases for the checker; run from the repo root with .venv/bin/python."""

import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("tool", "agents/data-checker/tools/check_dataset.py")
TOOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TOOL)

H = "event_time,available_at,close\n"
OHLC = "event_time,available_at,open,high,low,close\n"
Z1, Z2 = "2026-01-01T00:00:00Z", "2026-01-03T00:00:00Z"
CASES = [
    ("", ["no_rows"]),
    (H + "\n\n", ["no_rows"]),
    (H + "2026-01-01,2026-01-02,1\n", ["not_utc"]),
    (H + "20260101T000000Z,20260101T010000+0000,1\n", []),
    (H + "2026-01-01t00:00:00.123z,2026-01-01 01:00:00+00:00,1\n", []),
    (H + "2026-01-01T00:00:00+05:30,2026-01-01T00:00:00Z,1\r\n", ["not_utc"]),
    (H + f"2026-13-01T00:00:00Z,{Z2},1\n", ["unparseable_time"]),
    (H + f"2026-01-02T00:00:00Z,{Z2},1\n{Z1},{Z2},1\n", ["not_sorted"]),
    (H + f"{Z1},{Z2},1\n{Z1},{Z2}\n", ["duplicate_event_time", "non_finite_value"]),
    (OHLC + f"{Z1},{Z1},5,4,3,4\n", ["ohlc_inconsistent"]),
]

if __name__ == "__main__":
    for example in json.loads(Path("agents/data-checker/dev/examples.json").read_text(encoding="utf-8")):
        assert TOOL.check_dataset(example["csv"]) == example["expected"], example
    for csv, expected in CASES:
        got = TOOL.check_dataset(csv)
        print("ok " if got == expected else "BAD", got, expected)
