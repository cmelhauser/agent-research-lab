"""Regex synthesiser: tokenises positives into runs, learns run lengths, fixed text and separator sets."""

import re
from itertools import groupby

CLASSES = {"d": "[0-9]", "l": "[a-z]", "u": "[A-Z]"}


def _kind(ch: str) -> str:
    if "0" <= ch <= "9":
        return "d"
    if "a" <= ch <= "z":
        return "l"
    if "A" <= ch <= "Z":
        return "u"
    return "p"


def _tokens(text: str) -> list[tuple[str, str]]:
    """Split into maximal runs of digits, lowercase, uppercase; other characters stand alone."""
    out = []
    for kind, grp in groupby(text, _kind):
        chunk = "".join(grp)
        if kind == "p":
            out.extend(("p", c) for c in chunk)
        else:
            out.append((kind, chunk))
    return out


def _common_prefix(texts: list[str]) -> str:
    pre = texts[0]
    for t in texts[1:]:
        while not t.startswith(pre):
            pre = pre[:-1]
    return pre


def _run(kind: str, texts: list[str], many: bool) -> str:
    """Pattern for one run column."""
    if len(set(texts)) == 1 and (many or len(texts[0]) > 1 or kind != "d"):
        return re.escape(texts[0])
    pre = suf = ""
    if many and len(texts) >= 4:
        pre_try = _common_prefix(texts)
        rest = [t[len(pre_try) :] for t in texts]
        suf_try = _common_prefix([t[::-1] for t in rest])[::-1]
        core = [t[: len(t) - len(suf_try)] for t in rest]
        if all(core):
            pre, suf, texts = pre_try, suf_try, core
    lens = [len(t) for t in texts]
    lo, hi = min(lens), max(lens)
    quant = f"{{{lo}}}" if lo == hi else f"{{{lo},{hi}}}"
    return re.escape(pre) + CLASSES[kind] + quant + re.escape(suf)


def _group_pattern(group: list[list[tuple[str, str]]]) -> str:
    many = len(group) >= 2
    parts = []
    for col in zip(*group, strict=True):
        kind = col[0][0]
        texts = [c[1] for c in col]
        if kind == "p":
            chars = sorted(set(texts))
            body = "".join(re.escape(c) for c in chars)
            parts.append(body if len(chars) == 1 else f"[{body}]")
        else:
            parts.append(_run(kind, texts, many))
    return "".join(parts)


def synth(positives: list[str], negatives: list[str]) -> str:
    """Return a pattern (used with re.fullmatch) that accepts `positives` and rejects `negatives`."""
    if not positives:
        return "(?!)"
    groups: dict[tuple, list] = {}
    for p in positives:
        toks = _tokens(p)
        groups.setdefault(tuple(k for k, _ in toks), []).append(toks)
    pattern = "|".join(_group_pattern(g) for g in groups.values())
    try:
        rx = re.compile(pattern)
        ok = (
            len(pattern) < 300
            and all(rx.fullmatch(p) for p in positives)
            and not any(rx.fullmatch(n) for n in negatives)
        )
    except re.error:
        ok = False
    if ok:
        return pattern
    return "|".join(re.escape(p) for p in dict.fromkeys(positives))
