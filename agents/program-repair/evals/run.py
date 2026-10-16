"""Eval suite for program-repair: does the returned program pass hidden tests?

Each case gives the tool a small Python function (`f`) and eight input/output examples. Buggy cases differ
from the correct program by one edit; "correct" cases are already right and must stay right. The returned
source is run on 150 hidden inputs (all those that expose the bug, plus others) and must match the
reference on every one.
"""

# The grader runs the tool's returned source on purpose.
# pylint: disable=exec-used,broad-exception-caught
import contextlib
import copy
import importlib.util
import math
import random
import re
import signal
from pathlib import Path

HIDDEN_TESTS = 150
EXAMPLES = 10
TIMEOUT_S = 0.5


class SlowError(Exception):
    """A call took too long."""


def alarm(_signum, _frame):
    raise SlowError


def sample(param: dict, rng: random.Random):
    """A random in-domain value."""
    kind = param["type"]
    if kind == "int":
        return rng.randint(param["min"], param["max"])
    if kind == "float":
        return round(rng.uniform(param["min"], param["max"]), 3)
    if kind == "bool":
        return rng.random() < 0.5
    if kind == "str":
        return "".join(
            rng.choice(param["alphabet"]) for _ in range(rng.randint(param["min_len"], param["max_len"]))
        )
    return [
        rng.randint(param["min"], param["max"])
        for _ in range(rng.randint(param["min_len"], param["max_len"]))
    ]


def edges(param: dict, numbers: list[int]):
    """Boundary values for one parameter, including numbers that appear in the reference source."""
    kind = param["type"]
    if kind == "int":
        vals = {param["min"], param["max"], param["min"] + 1, param["max"] - 1, 0, 1, -1, 2}
        for n in numbers:
            vals |= {n - 1, n, n + 1}
        return sorted(v for v in vals if param["min"] <= v <= param["max"])
    if kind == "int_list":
        lo, hi = param["min_len"], param["max_len"]
        base = [
            [],
            [0],
            [1],
            [param["min"]],
            [param["max"]],
            [1, 1],
            [0, 0],
            [2, 1],
            [1, 2],
            [1, 2, 3],
            [3, 2, 1],
        ]
        return [x for x in base if lo <= len(x) <= hi and all(param["min"] <= v <= param["max"] for v in x)]
    if kind == "str":
        a = param["alphabet"]
        base = [a[0], a[:2], a[:3], a[:4], a[0] * param["max_len"], a[::-1][: param["max_len"]]]
        return [x for x in base if param["min_len"] <= len(x) <= param["max_len"]]
    return []


def inputs_for(program: dict, rng: random.Random) -> list[dict]:
    """A pool of distinct inputs: edge combinations and random draws."""
    numbers = [int(n) for n in re.findall(r"\d+", program["ref"])]
    params = program["params"]
    pool = [
        {p["name"]: rng.choice(edges(p, numbers) or [sample(p, rng)]) for p in params} for _ in range(150)
    ]
    pool += [{p["name"]: sample(p, rng) for p in params} for _ in range(450)]
    seen, out = set(), []
    for case in pool:
        key = repr(sorted(case.items()))
        if key not in seen:
            seen.add(key)
            out.append(case)
    return out


def compile_source(source: str):
    """The function `f` in `source`, or None if it does not compile or define f."""
    namespace: dict = {}
    try:
        exec(compile(source, "<repair>", "exec"), namespace)
    except Exception:
        return None
    func = namespace.get("f")
    return func if callable(func) else None


def call(func, args: dict):
    """('ok', value) or ('error', type); a slow call is an error."""
    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, TIMEOUT_S)
    try:
        return "ok", func(**copy.deepcopy(args))
    except SlowError:
        return "error", "SlowError"
    except Exception as e:
        return "error", type(e).__name__
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def same(a, b) -> bool:
    """Type-aware equality with a tolerance for floats."""
    if a[0] != b[0] or type(a[1]) is not type(b[1]):
        return False
    if isinstance(a[1], float):
        return math.isclose(a[1], b[1], rel_tol=1e-9, abs_tol=1e-12)
    return a[1] == b[1]


def build_case(program: dict, source: str, kind: str, index: int) -> dict:
    """Examples shown to the tool and hidden tests (all inputs where the variant is wrong, plus others)."""
    rng = random.Random(f"{program['name']}-{kind}-{index}")
    ref, shown = compile_source(program["ref"]), compile_source(source)
    pool = inputs_for(program, rng)
    rng.shuffle(pool)
    differs = [c for c in pool if not same(call(ref, c), call(shown, c))]
    chosen = differs[:2]
    for (
        c
    ) in pool:  # one input for each of the first few distinct correct answers, so examples show every outcome
        answer = repr(call(ref, c))
        if c not in chosen and answer not in {repr(call(ref, d)) for d in chosen[2:]} and len(chosen) < 6:
            chosen.append(c)
    chosen += [c for c in pool if c not in chosen][: EXAMPLES - len(chosen)]
    examples = [{"args": c, "expected": call(ref, c)[1]} for c in chosen]
    tests = differs + [c for c in pool if c not in differs]
    return {
        "source": source,
        "kind": kind,
        "examples": examples,
        "tests": tests[:HIDDEN_TESTS],
        "program": program,
    }


def cases(programs: list[dict]) -> list[dict]:
    """Every buggy variant plus the correct program of each entry."""
    out = []
    for program in programs:
        for n, bug in enumerate(program["bugs"]):
            out.append(build_case(program, bug, "buggy", n))
        out.append(build_case(program, program["ref"], "correct", 0))
    return out


def passes(case: dict, repaired) -> bool:
    """Whether the returned source matches the reference on every hidden test."""
    func = compile_source(repaired) if isinstance(repaired, str) else None
    if func is None:
        return False
    ref = compile_source(case["program"]["ref"])
    return all(same(call(ref, t), call(func, t)) for t in case["tests"])


def load_tool(agent_dir: Path):
    """The agent's repair function."""
    path = agent_dir / "tools" / "repair.py"
    spec = importlib.util.spec_from_file_location("program_repair_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.repair


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Share of cases whose returned program passes the hidden tests, split by case kind."""
    spec = importlib.util.spec_from_file_location("hidden_programs", Path(__file__).parent / "programs.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    repair = load_tool(agent_dir)
    tally = {"buggy": [0, 0], "correct": [0, 0]}
    for case in cases(module.PROGRAMS):
        repaired = None
        with contextlib.suppress(Exception):
            repaired = repair(case["source"], copy.deepcopy(case["examples"]))
        tally[case["kind"]][0] += passes(case, repaired)
        tally[case["kind"]][1] += 1
    total = sum(t[1] for t in tally.values())
    return {
        "pass_rate": sum(t[0] for t in tally.values()) / total,
        "repair_rate": tally["buggy"][0] / tally["buggy"][1],
        "preserve_rate": tally["correct"][0] / tally["correct"][1],
        "cases": float(total),
    }
