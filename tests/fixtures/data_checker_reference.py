"""Reference solution for data-checker: proves the hidden suite can be passed. Builders can't read tests/."""

import math
from datetime import UTC, datetime
from itertools import pairwise

TIME_COLUMNS = ("event_time", "available_at")
PRICE_COLUMNS = ("open", "high", "low", "close")
NON_FINITE = {"nan", "inf", "-inf", "+inf"}


def parse_time(text: str):
    """(datetime, has_explicit_utc) for an ISO timestamp, or None if it can't be parsed."""
    value = text.strip()
    utc = value.endswith("Z") or value.endswith("+00:00")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)), utc


def number(text: str):
    """The float in a cell, or None if it is empty, nan, inf or not numeric."""
    try:
        value = float(text.strip())
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def time_issues(column: dict) -> tuple[set[str], dict]:
    """Issues in the two time columns, and the parsed values of those that parsed."""
    issues, times = set(), {}
    for name in TIME_COLUMNS:
        if name in column:
            parsed = [parse_time(v) for v in column[name]]
            if any(p is None for p in parsed):
                issues.add("unparseable_time")
            elif not all(p[1] for p in parsed):
                issues.add("not_utc")
            times[name] = [p[0] if p else None for p in parsed]
    return issues, times


def ordering_issues(times: dict) -> set[str]:
    """Duplicate, unsorted and availability-before-event issues, when the times parsed."""
    issues, event = set(), times.get("event_time")
    if not event or None in event:
        return issues
    if len(set(event)) < len(event):
        issues.add("duplicate_event_time")
    if any(a > b for a, b in pairwise(event)):
        issues.add("not_sorted")
    avail = times.get("available_at")
    if avail and None not in avail and any(a < e for a, e in zip(avail, event, strict=True)):
        issues.add("available_before_event")
    return issues


def price_issues(column: dict) -> set[str]:
    """Negative prices and inconsistent open, high, low, close rows."""
    issues = set()
    for name in PRICE_COLUMNS:
        if name in column and any((n := number(v)) is not None and n <= 0 for v in column[name]):
            issues.add("negative_price")
    if all(name in column for name in PRICE_COLUMNS):
        rows = zip(*(map(number, column[n]) for n in PRICE_COLUMNS), strict=True)
        for o, h, low, c in (r for r in rows if None not in r):
            if h < max(o, c, low) or low > min(o, c, h):
                issues.add("ohlc_inconsistent")
    return issues


def check_dataset(csv_text: str) -> list[str]:
    """Sorted unique issue codes found in a CSV dataset."""
    lines = [ln for ln in csv_text.strip().splitlines() if ln.strip()]
    if len(lines) < 2:
        return ["no_rows"]
    header = [h.strip() for h in lines[0].split(",")]
    rows = [[c.strip() for c in ln.split(",")] for ln in lines[1:]]
    column = {name: [r[i] if i < len(r) else "" for r in rows] for i, name in enumerate(header)}
    issues = {f"missing_column:{c}" for c in TIME_COLUMNS if c not in header}
    found, times = time_issues(column)
    issues |= found | ordering_issues(times) | price_issues(column)
    for name, values in column.items():
        if name not in TIME_COLUMNS and any(v == "" or v.lower() in NON_FINITE for v in values):
            issues.add("non_finite_value")
    return sorted(issues)
