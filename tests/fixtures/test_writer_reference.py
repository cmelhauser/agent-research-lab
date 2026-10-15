"""Reference solution for test-writer: proves the hidden suite can be passed. Builders can't read tests/."""

# The grader runs the hidden function sources and the spec's constraint expressions on purpose.
# pylint: disable=eval-used,exec-used

import itertools
import random
import re


def numbers_in(text: str) -> list[float]:
    """Numeric literals mentioned in the description (thresholds worth probing)."""
    return [float(n) for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", text)]


def int_pool(param: dict, mentioned: list[float]) -> list:
    """Interesting ints: the ends of the range, small values, midpoint and every mentioned number +-1."""
    lo, hi = param["min"], param["max"]
    base = {lo, lo + 1, hi - 1, hi, 0, 1, 2, 3, 4, -1, (lo + hi) // 2}
    for n in mentioned:
        base |= {int(n) - 1, int(n), int(n) + 1}
    return sorted(v for v in base if lo <= v <= hi)


def float_pool(param: dict, mentioned: list[float]) -> list:
    """Interesting floats: ends, quartiles and any mentioned number inside the range."""
    lo, hi = param["min"], param["max"]
    base = {lo, hi, (lo + hi) / 2, lo + (hi - lo) / 4, lo + 3 * (hi - lo) / 4}
    base |= {n for n in mentioned if lo <= n <= hi}
    return sorted(float(v) for v in base)


def str_pool(param: dict) -> list:
    """Interesting strings: empty, each character alone, mixed and repeated strings, reversed alphabet."""
    alpha, lo, hi = param["alphabet"], param["min_len"], param["max_len"]
    pool = {"", alpha[0], alpha[-1], alpha[:hi], alpha[::-1][:hi], alpha[0] * hi, alpha[1:3] * 2}
    pool |= set(alpha)
    pool |= {a + b for a, b in itertools.product(alpha[:4], repeat=2)}
    pool |= {alpha[:n] + alpha[:n][::-1] for n in range(1, hi // 2 + 1)}
    pool |= {alpha[:n] + alpha[1:n][::-1] for n in range(2, hi // 2 + 2) if 2 * n - 1 <= hi}
    pool |= {alpha[i : i + hi] for i in range(0, len(alpha), 2)}
    return sorted(s for s in pool if lo <= len(s) <= hi)


def list_pool(param: dict) -> list:
    """Interesting lists: empty, singletons, duplicates, sorted, reversed and mixed-sign lists."""
    lo, hi, vmin, vmax = param["min_len"], param["max_len"], param["min"], param["max"]
    mid = [vmin, 0, vmax, 1, -1, 2, 3, 4, 5]
    mid = [v for v in mid if vmin <= v <= vmax]
    pool = [[], [vmin], [vmax], [0], [1], [vmax, vmax], [vmin, vmax], [vmax, vmin], [0, 0, 0]]
    pool += [mid[:4], mid[:5][::-1]]
    pool += [[vmax, vmax, vmin], [vmin, vmin, vmax], [1, 2, 3], [3, 2, 1], [2, 2, 1], [1, 2, 2], mid[:hi]]
    pool += [
        [5, 1, 4, 2],
        [5, 1, 4, 2, 3],
        [1, 3, 2],
        [4, 4, 4, 4],
        [vmin, 0, vmax, 1],
        list(range(vmin, vmin + hi)),
    ]
    pool += [[1, 1, 2, 3, 3], [3, 1], [1, 3], [vmin, vmin]]
    return [x for x in pool if lo <= len(x) <= hi and all(vmin <= v <= vmax for v in x)]


def pool_for(param: dict, mentioned: list[float]) -> list:
    """Candidate values for one parameter."""
    kind = param["type"]
    if kind == "int":
        return int_pool(param, mentioned)
    if kind == "float":
        return float_pool(param, mentioned)
    if kind == "bool":
        return [True, False]
    if kind == "choice":
        return list(param["choices"])
    if kind == "str":
        return str_pool(param)
    return list_pool(param)


def satisfies(spec: dict, case: dict) -> bool:
    """Whether a case meets every constraint."""
    allowed = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted, "set": set}
    return all(eval(c, {"__builtins__": allowed}, dict(case)) for c in spec["constraints"])


def candidate_cases(spec: dict, rng: random.Random) -> list[dict]:
    """One-parameter-at-a-time variations around a middle case, then random combinations."""
    mentioned = numbers_in(spec["description"])
    pools = {p["name"]: pool_for(p, mentioned) for p in spec["params"]}
    base = {n: pool[len(pool) // 2] for n, pool in pools.items()}
    cases = [{**base, name: value} for name, pool in pools.items() for value in pool]
    cases += [{n: rng.choice(pool) for n, pool in pools.items()} for _ in range(4000)]
    return cases


def write_tests(spec: dict, budget: int = 40) -> list[dict]:
    """Boundary and equivalence-class inputs seeded by the domains and the numbers in the description."""
    rng = random.Random(7)
    chosen, seen = [], set()
    for case in candidate_cases(spec, rng):
        key = repr(sorted(case.items()))
        if key not in seen and satisfies(spec, case):
            seen.add(key)
            chosen.append(case)
    head, rest = chosen[: len(spec["params"]) * 3], chosen[len(spec["params"]) * 3 :]
    rng.shuffle(rest)
    return (head + rest)[:budget]
