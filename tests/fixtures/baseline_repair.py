"""Baseline repairer: returns the program unchanged."""


def repair(source: str, examples: list[dict]) -> str:
    """Return a corrected version of `source` (here, the same text)."""
    del examples  # the baseline ignores them
    return source
