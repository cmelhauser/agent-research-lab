"""Eval suite for regex-synth: does the returned pattern classify hidden strings correctly?

Each target language is a sequence of parts (see targets.py) with a reference regular expression built from
them. A case gives the tool a dozen positive and a dozen negative strings (the positives include the shortest
and longest runs); the returned pattern is applied with re.fullmatch to about 200 hidden strings: members
and near-misses of the language. A case is solved only if every hidden string is classified correctly.
"""

# The grader compiles and runs the tool's returned pattern on purpose.
# pylint: disable=broad-exception-caught
import contextlib
import importlib.util
import random
import re
import signal
import string
from pathlib import Path

CASES_PER_TARGET = 2
MAX_PATTERN = 300
MATCH_TIMEOUT_S = 0.2
CALL_TIMEOUT_S = 20.0
HIDDEN_MEMBERS = 100
HIDDEN_NEAR = 100
HIDDEN_NOISE = 20
ALPHABET = string.digits + string.ascii_lowercase + string.ascii_uppercase + ".-_/:@#%$, ()"
KINDS = {
    "d": ("0123456789", "[0-9]"),
    "l": (string.ascii_lowercase, "[a-z]"),
    "u": (string.ascii_uppercase, "[A-Z]"),
}


class SlowError(Exception):
    """A call took too long."""


def alarm(_signum, _frame):
    raise SlowError


def timed(seconds: float, func, *args):
    """func(*args) under a wall-clock limit; raises SlowError when it runs out."""
    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return func(*args)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def reference(parts: list) -> str:
    """The regular expression a list of parts stands for."""
    out = []
    for part in parts:
        if part[0] == "lit":
            out.append(re.escape(part[1]))
        elif part[0] == "alt":
            out.append("(?:" + "|".join(re.escape(c) for c in part[1]) + ")")
        else:
            _, kind, lo, hi = part
            out.append(KINDS[kind][1] + (f"{{{lo}}}" if lo == hi else f"{{{lo},{hi}}}"))
    return "".join(out)


def member(parts: list, rng: random.Random, ends=None, alt_index: int | None = None) -> str:
    """One string of the language. `ends` ("min" or "max", or {part index: end}) fixes run lengths."""
    out = []
    for i, part in enumerate(parts):
        if part[0] == "lit":
            out.append(part[1])
        elif part[0] == "alt":
            out.append(part[1][alt_index % len(part[1])] if alt_index is not None else rng.choice(part[1]))
        else:
            _, kind, lo, hi = part
            end = ends if isinstance(ends, str) else (ends or {}).get(i)
            n = lo if end == "min" else hi if end == "max" else rng.randint(lo, hi)
            out.append("".join(rng.choice(KINDS[kind][0]) for _ in range(n)))
    return "".join(out)


def extremes(parts: list, rng: random.Random) -> list[str]:
    """Members that show every run at its shortest and longest, and every separator choice."""
    found = [member(parts, rng, "min"), member(parts, rng, "max")]
    for i, part in enumerate(parts):
        if part[0] == "cls" and part[2] != part[3]:
            found += [member(parts, rng, {i: end}) for end in ("min", "max")]
        if part[0] == "alt":
            found += [member(parts, rng, None, k) for k in range(len(part[1]))]
    return list(dict.fromkeys(found))


def mutate(text: str, rng: random.Random) -> str:
    """A string one small edit away from `text`."""
    i = rng.randrange(len(text))
    c = rng.choice(ALPHABET)
    edits = [text[:i] + text[i + 1 :], text[:i] + c + text[i:], text[:i] + c + text[i + 1 :]]
    edits += [text + text[-1], text[:-1], text[i] + text]
    if len(text) > 1:
        j = min(i, len(text) - 2)
        edits.append(text[:j] + text[j + 1] + text[j] + text[j + 2 :])
    return rng.choice(edits)


def near_misses(parts: list, rng: random.Random, ref: re.Pattern, count: int) -> list[str]:
    """Distinct strings outside the language that are close to members."""
    found: dict[str, None] = {}
    for _ in range(count * 40):
        text = mutate(member(parts, rng), rng)
        if text and not ref.fullmatch(text):
            found[text] = None
        if len(found) >= count:
            break
    return list(found)


def noise(ref: re.Pattern, rng: random.Random, count: int) -> list[str]:
    """Short random strings outside the language."""
    out = []
    while len(out) < count:
        text = "".join(rng.choice(ALPHABET) for _ in range(rng.randint(1, 12)))
        if not ref.fullmatch(text):
            out.append(text)
    return out


def build_case(target: dict, index: int) -> dict:
    """Examples shown to the tool, and hidden labelled strings (disjoint from the examples)."""
    rng = random.Random(f"{target['name']}-{index}")
    parts = target["parts"]
    ref = re.compile(reference(parts))
    positives = extremes(parts, rng)
    while len(positives) < 8:
        positives.append(member(parts, rng))
    positives = list(dict.fromkeys(positives))
    near = near_misses(parts, rng, ref, HIDDEN_NEAR + 10)
    negatives = near[:8] + noise(ref, rng, 2)
    shown = set(positives) | set(negatives)
    members = {member(parts, rng) for _ in range(HIDDEN_MEMBERS * 3)} - shown
    members = sorted(members)[:HIDDEN_MEMBERS]
    rng.shuffle(members)
    labelled = [(s, True) for s in members]
    labelled += [(s, False) for s in near[8:] if s not in shown][:HIDDEN_NEAR]
    labelled += [(s, False) for s in noise(ref, rng, HIDDEN_NOISE) if s not in shown]
    return {"target": target, "positives": positives, "negatives": negatives, "hidden": labelled}


def cases(targets: list[dict]) -> list[dict]:
    """Every target, several times with different examples."""
    return [build_case(t, n) for t in targets for n in range(CASES_PER_TARGET)]


def accuracy(case: dict, pattern) -> float | None:
    """Share of hidden strings classified correctly, or None if the pattern is unusable."""
    if not isinstance(pattern, str) or not pattern or len(pattern) > MAX_PATTERN:
        return None
    try:
        compiled = re.compile(pattern)
    except Exception:
        return None
    right = 0
    for text, label in case["hidden"]:
        try:
            got = timed(MATCH_TIMEOUT_S, compiled.fullmatch, text) is not None
        except Exception:
            got = None
        right += got is label
    return right / len(case["hidden"])


def load_tool(agent_dir: Path):
    """The agent's synth function."""
    path = agent_dir / "tools" / "synth.py"
    spec = importlib.util.spec_from_file_location("regex_synth_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.synth


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Solve rate, mean accuracy and the share of usable patterns across all cases."""
    spec = importlib.util.spec_from_file_location("hidden_targets", Path(__file__).parent / "targets.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    synth = load_tool(agent_dir)
    scores = []
    for case in cases(module.TARGETS):
        pattern = None
        with contextlib.suppress(Exception):
            pattern = timed(CALL_TIMEOUT_S, synth, list(case["positives"]), list(case["negatives"]))
        scores.append(accuracy(case, pattern))
    valid = [s for s in scores if s is not None]
    return {
        "solve_rate": sum(s == 1.0 for s in valid) / len(scores),
        "mean_accuracy": sum(valid) / len(scores),
        "valid_rate": len(valid) / len(scores),
        "cases": float(len(scores)),
    }
