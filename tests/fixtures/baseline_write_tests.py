"""Baseline test writer: all-minimum, all-maximum and all-middle inputs, ignoring constraints."""


def pick(param: dict, which: str):
    """One value of a parameter: its low end, high end or middle."""
    kind = param["type"]
    if kind in ("int", "float"):
        lo, hi = param["min"], param["max"]
        return {"low": lo, "high": hi, "mid": (lo + hi) // 2 if kind == "int" else (lo + hi) / 2}[which]
    if kind == "bool":
        return which == "high"
    if kind == "choice":
        return param["choices"][0 if which == "low" else -1]
    if kind == "str":
        return param["alphabet"][0] * (param["min_len"] if which == "low" else param["max_len"])
    return [param["min"]] * (param["min_len"] if which == "low" else param["max_len"])


def write_tests(spec: dict, budget: int = 40) -> list[dict]:
    """Return up to `budget` test inputs, each a dict from parameter name to value."""
    cases = [{p["name"]: pick(p, which) for p in spec["params"]} for which in ("low", "high", "mid")]
    return cases[:budget]
