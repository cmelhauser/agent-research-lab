"""General test writer: boundary candidates per parameter, then greedy coverage selection.

Candidates come from each parameter's domain edges and from numbers mentioned in the description
(probed on both sides). Whole cases are sampled, filtered by the spec's constraints, and chosen
greedily so every special value, ordering relation between parameters and pairing is covered early.
"""

import itertools
import math
import random
import re

NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
ALLOWED = {"len": len, "abs": abs, "min": min, "max": max, "sum": sum, "sorted": sorted, "set": set}


def description_numbers(spec: dict) -> list[float]:
    """Numbers mentioned in the description, in order, without duplicates."""
    found: list[float] = []
    for text in NUMBER.findall(spec.get("description", "")):
        value = float(text)
        if value not in found:
            found.append(value)
    return found


def numeric_candidates(param: dict, numbers: list[float]) -> list:
    """Special values for an int or float parameter, most important first."""
    is_int = param["type"] == "int"
    lo, hi = param["min"], param["max"]
    out: list = []

    def add(value) -> None:
        value = round(value) if is_int else round(float(value), 9)
        if lo <= value <= hi and value not in out:
            out.append(value)

    for value in (lo, hi):
        add(value)
    for n in numbers:
        add(n)
    steps = (1,) if is_int else (0.01, 0.5, 1)
    for n in numbers:
        for step in steps:
            add(n - step)
            add(n + step)
    for value in (lo + 1, hi - 1) if is_int else (lo + 0.01, hi - 0.01):
        add(value)
    for value in (0, 1, -1, 2):
        add(value)
    add((lo + hi) / 2)
    for n in numbers:
        for k in (2, 3):
            add(n * k)
        add(n / 2)
    return out


def string_candidates(param: dict, rng: random.Random) -> list:
    """Special strings: each alphabet character, runs, alternations, palindromes, extreme lengths."""
    alpha, lo, hi = param["alphabet"], param["min_len"], param["max_len"]
    lengths = sorted({n for n in (lo, lo + 1, 2, 3, hi - 1, hi, (lo + hi) // 2) if lo <= n <= hi})
    out: list[str] = []

    def add(value: str) -> None:
        if lo <= len(value) <= hi and value not in out:
            out.append(value)

    for n in lengths:
        add("")
        for ch in alpha:
            add(ch * n)
        add("".join(alpha[i % len(alpha)] for i in range(n)))
        add("".join(alpha[-1 - i % len(alpha)] for i in range(n)))
        if len(alpha) > 1:
            add("".join(alpha[(i % 2) * (len(alpha) - 1)] for i in range(n)))
        half = "".join(rng.choice(alpha) for _ in range((n + 1) // 2))
        add(half + half[::-1][n % 2 :])
    for ch in alpha:
        for n in lengths:
            for pos in (0, n - 1):
                if n > 1:
                    base = alpha[0] if ch != alpha[0] else alpha[-1]
                    add(base * pos + ch + base * (n - pos - 1))
    for _ in range(6):
        add("".join(rng.choice(alpha) for _ in range(rng.choice(lengths) if lengths else 0)))
    return out


def list_candidates(param: dict, numbers: list[float], rng: random.Random) -> list:
    """Special lists: empty, singletons, runs, duplicates in several places, sorted and reversed."""
    lo, hi, vmin, vmax = param["min_len"], param["max_len"], param["min"], param["max"]
    vals = numeric_candidates({"type": "int", "min": vmin, "max": vmax}, numbers)
    mid = (vmin + vmax) // 2
    lengths = sorted({n for n in (lo, lo + 1, 2, 3, 4, hi - 1, hi, (lo + hi) // 2) if lo <= n <= hi})
    out: list[list[int]] = []

    def add(value: list[int]) -> None:
        if lo <= len(value) <= hi and value not in out:
            out.append(value)

    for n in lengths:
        for v in [*vals[:4], mid]:
            add([v] * n)
        distinct = [vals[i % len(vals)] for i in range(n)]
        add(distinct)
        add(distinct[::-1])
        add(sorted(distinct))
        add(sorted(distinct, reverse=True))
        if n >= 2:
            add([vmin, vmax] * (n // 2) + [vmin] * (n % 2))
            add(distinct[:-1] + distinct[:1])
            add(distinct[:1] + distinct[1:-1] + distinct[1:2])
            add(distinct[:1] * 2 + distinct[2:])
            add(distinct[:-2] + [distinct[-1]] * 2)
        for _ in range(3):
            add([rng.choice(vals) for _ in range(n)])
            add([rng.randint(vmin, vmax) for _ in range(n)])
    for n in lengths:
        for v in vals[:6]:
            add([mid] * (n - 1) + [v])
            add([v] + [mid] * (n - 1))
    return out


def candidates(param: dict, numbers: list[float], rng: random.Random) -> list:
    """Special values of one parameter."""
    kind = param["type"]
    if kind in ("int", "float"):
        return numeric_candidates(param, numbers)
    if kind == "bool":
        return [False, True]
    if kind == "choice":
        return list(param["choices"])
    if kind == "str":
        return string_candidates(param, rng)
    return list_candidates(param, numbers, rng)


def random_value(param: dict, rng: random.Random):
    """A random in-domain value."""
    kind = param["type"]
    if kind == "int":
        return rng.randint(param["min"], param["max"])
    if kind == "float":
        return round(rng.uniform(param["min"], param["max"]), 6)
    if kind == "bool":
        return rng.random() < 0.5
    if kind == "choice":
        return rng.choice(param["choices"])
    if kind == "str":
        n = rng.randint(param["min_len"], param["max_len"])
        return "".join(rng.choice(param["alphabet"]) for _ in range(n))
    n = rng.randint(param["min_len"], param["max_len"])
    return [rng.randint(param["min"], param["max"]) for _ in range(n)]


def satisfies(spec: dict, case: dict) -> bool:
    """Whether every constraint holds for the case."""
    try:
        return all(eval(c, {"__builtins__": ALLOWED}, dict(case)) for c in spec["constraints"])  # pylint: disable=eval-used
    except Exception:  # pylint: disable=broad-exception-caught
        return False


def sign(a, b) -> int:
    """Three-way comparison."""
    return (a > b) - (a < b)


def string_features(name: str, v: str) -> dict:
    """Coverage features of a string value."""
    feats = {
        ("slen", name, len(v)): 1.5,
        ("sfirst", name, v[:1]): 0.5,
        ("slast", name, v[-1:]): 0.5,
        ("spal", name, v == v[::-1], len(v) > 1): 1.0,
        ("ssame", name, len(set(v)) <= 1, len(v) > 1): 1.0,
        ("sadj", name, any(a == b for a, b in itertools.pairwise(v))): 1.0,
        ("sdistinct", name, len(set(v))): 0.5,
    }
    for ch in set(v):
        feats[("schar", name, ch)] = 0.7
    return feats


def list_features(name: str, v: list, numbers: list[float]) -> dict:
    """Coverage features of an int list value."""
    feats = {
        ("llen", name, len(v)): 1.5,
        ("ldup", name, len(set(v)) < len(v)): 1.0,
        ("ldups", name, len(v) - len(set(v))): 0.5,
        ("lsort", name, v == sorted(v), v == sorted(v, reverse=True), len(v) > 1): 1.0,
        ("lsame", name, len(set(v)) <= 1, len(v) > 1): 1.0,
        ("lfirst", name, tuple(v[:1]), tuple(v[-1:]) if len(v) > 1 else None): 0.5,
        ("lext", name, min(v, default=None), max(v, default=None)): 0.8,
        ("ladj", name, any(a == b for a, b in itertools.pairwise(v))): 1.0,
        ("lends", name, len(v) > 1 and v[0] == v[-1]): 1.0,
    }
    for n in numbers:
        feats[("lsum", name, n, sign(sum(v), n))] = 0.8
        feats[("lcnt", name, n, sum(1 for x in v if x > n), sum(1 for x in v if x == n))] = 0.4
    return feats


def features(spec: dict, case: dict, special: dict, numbers: list[float]) -> dict:  # pylint: disable=too-many-locals
    """Coverage features of a case, each with a weight."""
    feats: dict = {}
    singles = {}
    for p in spec["params"]:
        name, v, kind = p["name"], case[p["name"]], p["type"]
        if kind in ("int", "float"):
            rank = special[name].index(v) if v in special[name] else -1
            tag = ("v", name, v) if rank >= 0 else ("other", name)
            feats[tag] = 3.0 / (1 + rank / 4) if rank >= 0 else 0.0
            singles[name] = tag
        elif kind in ("bool", "choice"):
            singles[name] = ("v", name, v)
            feats[singles[name]] = 2.0
        elif kind == "str":
            feats.update(string_features(name, v))
            singles[name] = ("slen", name, len(v))
        else:
            feats.update(list_features(name, v, numbers))
            singles[name] = ("llen", name, len(v))
    for p, q in itertools.combinations(spec["params"], 2):
        pn, qn = p["name"], q["name"]
        a, b = case[pn], case[qn]
        if p["type"] in ("int", "float") and q["type"] in ("int", "float"):
            feats[("rel", pn, qn, sign(a, b))] = 2.0
        elif p["type"] == q["type"] and p["type"] in ("str", "int_list"):
            feats[("rel", pn, qn, a == b)] = 1.5
            feats[("rellen", pn, qn, sign(len(a), len(b)))] = 1.0
        feats[("pair", singles[pn], singles[qn])] = 0.5
    return feats


def write_tests(spec: dict, budget: int = 40) -> list[dict]:  # noqa: PLR0912  # pylint: disable=too-many-locals,too-many-branches
    """Return up to `budget` test inputs, each a dict from parameter name to value."""
    rng = random.Random(12345)
    params = spec["params"]
    numbers = description_numbers(spec)
    special = {p["name"]: candidates(p, numbers, rng) for p in params}
    pool: list[dict] = []
    seen: set = set()

    def offer(case: dict) -> None:
        key = repr(sorted(case.items()))
        if key not in seen and satisfies(spec, case):
            seen.add(key)
            pool.append(case)

    bases = [{p["name"]: random_value(p, rng) for p in params}]
    for k in range(3):
        bases.append({n: opts[min(k, len(opts) - 1)] for n, opts in special.items()})
    for base in bases:
        for p in params:
            for v in special[p["name"]]:
                offer({**base, p["name"]: v})
    numeric = [p for p in params if p["type"] in ("int", "float", "str", "int_list")]
    for p, q in itertools.combinations(numeric, 2):
        if p["type"] == q["type"]:
            for v in special[p["name"]]:
                offer({**bases[0], p["name"]: v, q["name"]: v})
    for _ in range(4000):
        case = {}
        for p in params:
            options = special[p["name"]]
            if options and rng.random() < 0.8:
                case[p["name"]] = rng.choice(options[: rng.choice((4, 8, len(options)))])
            else:
                case[p["name"]] = random_value(p, rng)
        offer(case)
    for _ in range(300):
        offer({p["name"]: random_value(p, rng) for p in params})

    feat = [features(spec, c, special, numbers) for c in pool]
    covered: set = set()
    chosen: list[dict] = []
    remaining = list(range(len(pool)))
    while remaining and len(chosen) < budget:
        best = max(remaining, key=lambda i: sum(w for f, w in feat[i].items() if f not in covered))
        covered.update(feat[best])
        chosen.append(pool[best])
        remaining.remove(best)
    return [c for c in chosen if all(not isinstance(v, float) or math.isfinite(v) for v in c.values())]
