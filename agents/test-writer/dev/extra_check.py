"""Validity smoke test on a spec with strings, constraints, choices and lists (run from the repo root)."""

from check import HERE, is_valid, load

SPEC = {
    "name": "x",
    "description": "Counts vowels; passwords of 8 chars or more are strong; discount 15 percent over 100.",
    "params": [
        {"name": "s", "type": "str", "alphabet": "aeb1 Z", "min_len": 0, "max_len": 12},
        {"name": "lo", "type": "int", "min": 0, "max": 20},
        {"name": "hi", "type": "int", "min": 0, "max": 20},
        {"name": "m", "type": "choice", "choices": ["a", "b", "c"]},
        {"name": "xs", "type": "int_list", "min_len": 1, "max_len": 6, "min": -5, "max": 5},
    ],
    "constraints": ["lo <= hi", "len(xs) >= 1"],
}

if __name__ == "__main__":
    tool = load(HERE.parent / "tools" / "write_tests.py", "tool")
    cases = tool.write_tests(SPEC, 40)
    print(len(cases), sum(is_valid(SPEC, c) for c in cases))
    print(cases[:4])
