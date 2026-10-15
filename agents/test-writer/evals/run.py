"""Eval suite for test-writer: do the generated inputs expose hidden bugs?

For each hidden function the tool receives only its spec and returns test inputs. Inputs that break the
spec (a value outside its domain, a violated constraint, extra or missing parameters) are invalid and
never run. The valid inputs run against the correct reference and against buggy mutants; a mutant is
killed when its result (or crash) differs from the reference's on some input.
"""

# The grader runs the hidden function sources and the spec's constraint expressions on purpose.
# pylint: disable=eval-used,exec-used

import copy
import importlib.util
import math
from pathlib import Path

BUDGET = 40
ALLOWED = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted, "set": set}


def in_range(value, lo, hi, kinds) -> bool:
    """A number of an allowed kind (never a bool) inside [lo, hi]."""
    if not isinstance(value, kinds) or isinstance(value, bool):
        return False
    return lo <= value <= hi and not math.isnan(value)


def valid_value(param: dict, value) -> bool:
    """Whether one value belongs to its parameter's domain."""
    kind = param["type"]
    if kind == "int":
        return in_range(value, param["min"], param["max"], int)
    if kind == "float":
        return in_range(value, param["min"], param["max"], (int, float)) and math.isfinite(value)
    if kind == "bool":
        return isinstance(value, bool)
    if kind == "choice":
        return value in param["choices"]
    if kind == "str":
        ok = isinstance(value, str) and param["min_len"] <= len(value) <= param["max_len"]
        return ok and all(c in param["alphabet"] for c in value)
    ok = isinstance(value, list) and param["min_len"] <= len(value) <= param["max_len"]
    return ok and all(in_range(v, param["min"], param["max"], int) for v in value)


def is_valid(spec: dict, case) -> bool:
    """A case is valid when it names exactly the spec's parameters, in-domain, satisfying every constraint."""
    names = [p["name"] for p in spec["params"]]
    if not isinstance(case, dict) or set(case) != set(names):
        return False
    if not all(valid_value(p, case[p["name"]]) for p in spec["params"]):
        return False
    try:
        return all(eval(c, {"__builtins__": ALLOWED}, dict(case)) for c in spec["constraints"])
    except Exception:  # pylint: disable=broad-exception-caught
        return False


def compile_function(source: str):
    """The function `f` defined by a source string."""
    namespace: dict = {}
    exec(source, namespace)
    return namespace["f"]


def outcome(func, case: dict):
    """What the function does on a case: ('ok', value) or ('error', exception type)."""
    try:
        return "ok", func(**{k: (list(v) if isinstance(v, list) else v) for k, v in case.items()})
    except Exception as e:  # pylint: disable=broad-exception-caught
        return "error", type(e).__name__


def same(a, b) -> bool:
    """Equality that also distinguishes types (a string from an int, a float from an int)."""
    if a[0] != b[0] or type(a[1]) is not type(b[1]):
        return False
    if isinstance(a[1], float):
        return math.isclose(a[1], b[1], rel_tol=1e-9, abs_tol=1e-12)
    return a[1] == b[1]


def killed(reference, mutant, cases: list[dict]) -> bool:
    """Whether any case separates the mutant from the reference."""
    return any(not same(outcome(reference, c), outcome(mutant, c)) for c in cases)


def load_tool(agent_dir: Path):
    """The agent's write_tests function."""
    path = agent_dir / "tools" / "write_tests.py"
    spec = importlib.util.spec_from_file_location("test_writer_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.write_tests


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Mutation score over every hidden mutant, and the share of produced inputs that were valid."""
    functions = importlib.util.spec_from_file_location(
        "hidden_functions", Path(__file__).parent / "functions.py"
    )
    module = importlib.util.module_from_spec(functions)
    functions.loader.exec_module(module)
    write_tests = load_tool(agent_dir)
    kills = mutants = produced = valid = 0
    for entry in module.FUNCTIONS:
        spec = entry["spec"]
        try:
            raw = write_tests(copy.deepcopy(spec), BUDGET)
        except Exception:  # pylint: disable=broad-exception-caught
            raw = []
        cases = raw[:BUDGET] if isinstance(raw, list) else []
        good = [c for c in cases if is_valid(spec, c)]
        produced, valid = produced + len(cases), valid + len(good)
        reference = compile_function(entry["ref"])
        for source in entry["mutants"]:
            mutants += 1
            kills += killed(reference, compile_function(source), good)
    return {
        "mutation_score": kills / mutants,
        "validity": valid / produced if produced else 0.0,
        "functions": float(len(module.FUNCTIONS)),
    }
