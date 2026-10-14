"""Score tools/write_tests.py on the public practice functions (run from the repo root).

    .venv/bin/python agents/test-writer/dev/check.py

Prints, for each practice function, how many inputs were valid and which variants survived. The hidden
suite uses the same validity and kill rules on different functions.
"""

import copy
import importlib.util
import math
from pathlib import Path

HERE = Path(__file__).parent
BUDGET = 40


def load(path: Path, name: str):
    """Import a module from a file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def valid_value(param: dict, value) -> bool:
    """Whether one value belongs to its parameter's domain."""
    kind = param["type"]
    if kind in ("int", "float"):
        kinds = int if kind == "int" else (int, float)
        ok = isinstance(value, kinds) and not isinstance(value, bool) and math.isfinite(value)
        return ok and param["min"] <= value <= param["max"]
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "choice":
        return value in param["choices"]
    if kind == "str":
        ok = isinstance(value, str) and param["min_len"] <= len(value) <= param["max_len"]
        return ok and all(c in param["alphabet"] for c in value)
    ok = isinstance(value, list) and param["min_len"] <= len(value) <= param["max_len"]
    return ok and all(isinstance(v, int) and param["min"] <= v <= param["max"] for v in value)


def is_valid(spec: dict, case) -> bool:
    """Exactly the spec's parameters, each in its domain, every constraint true."""
    names = {p["name"] for p in spec["params"]}
    if not isinstance(case, dict) or set(case) != names:
        return False
    if not all(valid_value(p, case[p["name"]]) for p in spec["params"]):
        return False
    allowed = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted, "set": set}
    return all(eval(c, {"__builtins__": allowed}, dict(case)) for c in spec["constraints"])


def run_function(source: str, case: dict):
    """The result of the function in `source` on a case, or the exception type it raised."""
    namespace: dict = {}
    exec(source, namespace)
    try:
        return namespace["f"](**copy.deepcopy(case))
    except Exception as e:
        return type(e).__name__


def main() -> None:
    """Report validity and surviving variants per practice function."""
    tool = load(HERE.parent / "tools" / "write_tests.py", "tool")
    practice = load(HERE / "functions.py", "practice").PRACTICE
    for entry in practice:
        spec = entry["spec"]
        cases = tool.write_tests(copy.deepcopy(spec), BUDGET)[:BUDGET]
        good = [c for c in cases if is_valid(spec, c)]
        alive = [
            i
            for i, mutant in enumerate(entry["mutants"])
            if all(run_function(mutant, c) == run_function(entry["ref"], c) for c in good)
        ]
        print(f"{spec['name']}: {len(good)}/{len(cases)} valid inputs, surviving variants: {alive}")


if __name__ == "__main__":
    main()
