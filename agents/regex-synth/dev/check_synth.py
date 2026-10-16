"""Score tools/synth.py on the public practice languages (run from the repo root).

    .venv/bin/python agents/regex-synth/dev/check_synth.py

It builds examples and hidden strings roughly the way the grader does (the positives include the shortest
and longest runs; hidden strings are members and near-misses). The hidden languages are different and more
numerous.
"""

import importlib.util
import random
import re
import string
from pathlib import Path

HERE = Path(__file__).parent
ALPHABET = string.digits + string.ascii_letters + ".-_/:@#%$, ()"
KINDS = {
    "d": (string.digits, "[0-9]"),
    "l": (string.ascii_lowercase, "[a-z]"),
    "u": (string.ascii_uppercase, "[A-Z]"),
}


def load(path: Path, name: str):
    """Import a module from a file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def regex(parts: list) -> re.Pattern:
    """The regular expression a list of parts stands for."""
    out = []
    for part in parts:
        if part[0] == "lit":
            out.append(re.escape(part[1]))
        elif part[0] == "alt":
            out.append("[" + "".join(re.escape(c) for c in part[1]) + "]")
        else:
            out.append(f"{KINDS[part[1]][1]}{{{part[2]},{part[3]}}}")
    return re.compile("".join(out))


def member(parts: list, rng: random.Random, end: str | None = None) -> str:
    """A random string of the language; `end` fixes every run at "min" or "max" length."""
    out = []
    for part in parts:
        if part[0] == "lit":
            out.append(part[1])
        elif part[0] == "alt":
            out.append(rng.choice(part[1]))
        else:
            n = part[2] if end == "min" else part[3] if end == "max" else rng.randint(part[2], part[3])
            out.append("".join(rng.choice(KINDS[part[1]][0]) for _ in range(n)))
    return "".join(out)


def near_miss(text: str, rng: random.Random) -> str:
    """A string one edit away from `text`."""
    i = rng.randrange(len(text))
    return rng.choice([text[:i] + text[i + 1 :], text[:i] + rng.choice(ALPHABET) + text[i:], text + text[-1]])


def main() -> None:
    """Report accuracy on hidden strings for every practice language."""
    synth = load(HERE.parent / "tools" / "synth.py", "tool").synth
    for lang in load(HERE / "practice.py", "practice").PRACTICE:
        rng = random.Random(lang["name"])
        ref = regex(lang["parts"])
        positives = [member(lang["parts"], rng, "min"), member(lang["parts"], rng, "max")]
        positives += [member(lang["parts"], rng) for _ in range(6)]
        negatives = [t for t in (near_miss(p, rng) for p in positives * 2) if not ref.fullmatch(t)][:8]
        mine = re.compile(synth(list(positives), list(negatives)))
        tests = [member(lang["parts"], rng) for _ in range(100)]
        tests += [
            t
            for t in (near_miss(member(lang["parts"], rng), rng) for _ in range(150))
            if not ref.fullmatch(t)
        ]
        right = sum((mine.fullmatch(t) is not None) == (ref.fullmatch(t) is not None) for t in tests)
        print(f"{lang['name']}: {right}/{len(tests)} correct {'ok' if right == len(tests) else 'WRONG'}")


if __name__ == "__main__":
    main()
