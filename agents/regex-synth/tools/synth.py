"""Baseline regex synthesiser: matches exactly the positive examples."""

import re


def synth(positives: list[str], negatives: list[str]) -> str:
    """Return a pattern (used with re.fullmatch) that accepts `positives` and rejects `negatives`."""
    del negatives  # the baseline ignores them
    if not positives:
        return "(?!)"
    return "|".join(re.escape(p) for p in positives)
