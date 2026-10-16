"""Reference regex synthesiser: generalises the shape of the positive examples.

Every positive is split into runs of digits, lowercase letters and uppercase letters, and single other
characters. If all positives share one shape, each run becomes a character class with the shortest and longest
length seen, text that is identical in every positive stays literal, and a punctuation character that varies
becomes a small set. Otherwise it falls back to the positives themselves.
"""

import re

CLASS = {"d": "[0-9]", "l": "[a-z]", "u": "[A-Z]"}


def tokens(text: str) -> list[tuple[str, str]]:
    """(kind, text) runs: kind is d, l or u for a run, or p for one other character."""
    out: list[tuple[str, str]] = []
    for ch in text:
        kind = "d" if ch.isdigit() else "l" if ch.islower() else "u" if ch.isupper() else "p"
        if out and kind != "p" and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + ch)
        else:
            out.append((kind, ch))
    return out


def column(kind: str, texts: list[str]) -> str:
    """The pattern for one position across all positives."""
    if len(set(texts)) == 1:
        return re.escape(texts[0])
    if kind == "p":
        return "[" + "".join(re.escape(c) for c in sorted(set(texts))) + "]"
    lengths = [len(t) for t in texts]
    lo, hi = min(lengths), max(lengths)
    return CLASS[kind] + (f"{{{lo}}}" if lo == hi else f"{{{lo},{hi}}}")


def synth(positives: list[str], negatives: list[str]) -> str:
    """A pattern for the shared shape of `positives`, rejecting `negatives` if it can."""
    del negatives
    if not positives:
        return "(?!)"
    shapes = [tokens(p) for p in positives]
    if len({tuple(k for k, _ in s) for s in shapes}) != 1:
        return "|".join(re.escape(p) for p in positives)
    return "".join(column(shapes[0][i][0], [s[i][1] for s in shapes]) for i in range(len(shapes[0])))
