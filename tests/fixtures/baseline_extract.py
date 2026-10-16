"""Baseline extractor: finds ISO dates (YYYY-MM-DD) only."""

import re
from datetime import date


def extract(text: str) -> list[str]:
    """Return the normalised dates and times found in `text` (here, only plain ISO dates)."""
    found = []
    for match in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        try:
            date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            continue
        found.append(match[0])
    return found
