"""Point-in-time dataset checker: validates CSV text against the lab's data invariants."""

import itertools
import math
import re
from datetime import UTC, datetime, timedelta

_DATE = r"(?P<y>\d{4})(?P<dsep>-?)(?P<mo>\d{2})(?P=dsep)(?P<d>\d{2})"
_TIME = r"(?P<h>\d{2})(?:(?P<tsep>:?)(?P<mi>\d{2})(?:(?P=tsep)(?P<s>\d{2})(?:[.,](?P<f>\d+))?)?)?"
_ZONE = r"(?P<z>[Zz]|(?P<sign>[+-])(?P<oh>\d{2})(?::?(?P<om>\d{2}))?)"
_TIMESTAMP = re.compile(rf"^{_DATE}(?:[Tt ]{_TIME}{_ZONE}?)?$")
_TIME_COLUMNS = ("event_time", "available_at")
_PRICES = ("open", "high", "low", "close")
_NON_FINITE = {"", "nan", "inf", "-inf", "+inf", "infinity", "-infinity", "+infinity"}


def _parse_time(text: str):
    """Return (instant, has_utc_marker) or None when text is not an ISO 8601 timestamp."""
    match = _TIMESTAMP.match(text)
    if not match:
        return None
    parts = match.groupdict()
    hour = int(parts["h"] or 0)
    minute = int(parts["mi"] or 0)
    second = int(parts["s"] or 0)
    if hour > 23 or minute > 59 or second > 59:
        return None
    try:
        base = datetime(int(parts["y"]), int(parts["mo"]), int(parts["d"]), hour, minute, second)
    except ValueError:
        return None
    if parts["f"]:
        base += timedelta(microseconds=int(parts["f"][:6].ljust(6, "0")))
    offset = timedelta(0)
    is_utc = False
    if parts["z"]:
        if parts["sign"]:
            off_h, off_m = int(parts["oh"]), int(parts["om"] or 0)
            if off_h > 23 or off_m > 59:
                return None
            offset = timedelta(hours=off_h, minutes=off_m)
            if parts["sign"] == "-":
                offset = -offset
        is_utc = offset == timedelta(0)
    return (base - offset).replace(tzinfo=UTC), is_utc


def _as_float(text: str):
    try:
        return float(text)
    except ValueError:
        return None


def _time_issues(rows: list[list[str]], index: int, issues: set[str]):
    """Parse one time column; return the instants, or None if any value fails to parse."""
    instants = []
    failed = False
    for row in rows:
        parsed = _parse_time(row[index])
        if parsed is None:
            failed = True
            continue
        instants.append(parsed[0])
        if not parsed[1]:
            issues.add("not_utc")
    if failed:
        issues.add("unparseable_time")
        return None
    return instants


def _order_issues(event, avail) -> set[str]:
    issues = set()
    if event:
        if len(set(event)) < len(event):
            issues.add("duplicate_event_time")
        if any(later < earlier for earlier, later in itertools.pairwise(event)):
            issues.add("not_sorted")
    if event and avail and any(a < e for e, a in zip(event, avail, strict=True)):
        issues.add("available_before_event")
    return issues


def _value_issues(header: list[str], rows: list[list[str]]) -> set[str]:
    issues = set()
    for index, name in enumerate(header):
        if name in _TIME_COLUMNS:
            continue
        column = [row[index] for row in rows]
        if any(cell.lower() in _NON_FINITE for cell in column):
            issues.add("non_finite_value")
        numbers = [_as_float(cell) for cell in column]
        if name in _PRICES and any(v is not None and math.isfinite(v) and v <= 0 for v in numbers):
            issues.add("negative_price")
    return issues


def _ohlc_inconsistent(header: list[str], rows: list[list[str]]) -> bool:
    if not all(name in header for name in _PRICES):
        return False
    columns = [header.index(name) for name in _PRICES]
    for row in rows:
        values = [_as_float(row[i]) for i in columns]
        if any(v is None or not math.isfinite(v) for v in values):
            continue
        o, h, low, c = values
        if h < max(o, c, low) or low > min(o, c, h):
            return True
    return False


def check_dataset(csv_text: str) -> list[str]:
    """Return the sorted unique issue codes found in a CSV dataset."""
    text = csv_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line for line in text.split("\n") if line.strip()]
    header = [cell.strip() for cell in lines[0].split(",")] if lines else []
    rows = [[cell.strip() for cell in line.split(",")] for line in lines[1:]]
    if not rows:
        return ["no_rows"]
    rows = [row + [""] * (len(header) - len(row)) for row in rows]
    issues: set[str] = set()
    times = {}
    for column in _TIME_COLUMNS:
        if column in header:
            times[column] = _time_issues(rows, header.index(column), issues)
        else:
            issues.add(f"missing_column:{column}")
    issues |= _order_issues(times.get("event_time"), times.get("available_at"))
    issues |= _value_issues(header, rows)
    if _ohlc_inconsistent(header, rows):
        issues.add("ohlc_inconsistent")
    return sorted(issues)
