"""Date and time extractor: finds many date formats, optional times and time zones, and normalises them."""

import re
from datetime import date

MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
MON = (
    r"(?P<{0}>(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?)"
)
DASH = r"\s*[-" + chr(0x2013) + chr(0x2014) + r"]\s*"
ORD = r"(?:st|nd|rd|th)?"
TZ_OFFSETS = {
    "Z": 0,
    "UTC": 0,
    "GMT": 0,
    "EST": -5,
    "EDT": -4,
    "CST": -6,
    "CDT": -5,
    "MST": -7,
    "MDT": -6,
    "PST": -8,
    "PDT": -7,
    "CET": 1,
    "CEST": 2,
}
NUM_OFF = r"[+-]\d{2}(?::?\d{2})?(?!\d)"
TIME_RE = re.compile(
    r"(?:\s*(?-i:T)\s*|\s*[@,]\s*(?:at\s+)?|\s+at\s+|\s+)"
    r"(?P<h>\d{1,2})(?::(?P<m>\d{2})(?::(?P<s>\d{2})(?:[.,]\d+)?)?)?"
    r"(?:\s*(?P<ap>[ap])\.?m\b\.?)?"
    r"(?:\s*(?P<tz>CEST|CET|[ECMP][SD]T|UTC|GMT|Z)(?![A-Za-z0-9])(?:\s*(?P<off2>" + NUM_OFF + r"))?"
    r"|\s*(?P<off>" + NUM_OFF + r"))?",
    re.IGNORECASE,
)
SEP = r"[\s\-./]*"
YEAR = r"(?P<y>\d{4})(?!\d)"
Y2 = r"(?P<y>\d{2})(?![\d:])"
LB = r"(?<![\w.\-/])"
DAY = r"(?P<{0}>\d{{1,2}})(?!\d)"


def _year2(text: str) -> int:
    value = int(text)
    if len(text) == 4:
        return value
    return 2000 + value if value < 70 else 1900 + value


def _valid(year: int, month: int, day: int) -> bool:
    try:
        date(year, month, day)
    except ValueError:
        return False
    return True


def _time_suffix(text: str, end: int) -> tuple[str, int]:
    """Parse an optional time (and zone) starting at `end`; return its normalised suffix and new end."""
    match = TIME_RE.match(text, end)
    if not match or (match["m"] is None and match["ap"] is None):
        return "", end
    hour = int(match["h"])
    minute = int(match["m"] or 0)
    if match["ap"]:
        if not 1 <= hour <= 12:
            return "", end
        hour = hour % 12 + (12 if match["ap"].lower() == "p" else 0)
    elif hour > 23:
        return "", end
    if minute > 59 or (match["s"] and int(match["s"]) > 59):
        return "", end
    out = f"T{hour:02d}:{minute:02d}" + (f":{match['s']}" if match["s"] else "")
    offset = match["off"] or match["off2"]
    if offset:
        sign = -1 if offset[0] == "-" else 1
        digits = offset[1:].replace(":", "")
        oh, om = int(digits[:2]), int(digits[2:] or 0)
        if oh > 14 or om > 59:
            return out, match.end() if not match["tz"] else match.end("tz")
        out += f"{'-' if sign < 0 else '+'}{oh:02d}:{om:02d}"
    elif match["tz"]:
        hours = TZ_OFFSETS[match["tz"].upper()]
        out += f"{'-' if hours < 0 else '+'}{abs(hours):02d}:00"
    return out, match.end()


def _patterns() -> list[tuple[re.Pattern, str]]:
    flags = re.IGNORECASE
    mon1, mon2 = MON.format("mon"), MON.format("mon")
    return [
        # ranges first: "May 3-5, 2024" and "3-5 May 2024"
        (
            re.compile(
                LB
                + mon1
                + r"\s*"
                + DAY.format("d1")
                + ORD
                + DASH
                + DAY.format("d2")
                + ORD
                + r"\s*,?\s*"
                + YEAR,
                flags,
            ),
            "mrange",
        ),
        (
            re.compile(
                LB
                + DAY.format("d1")
                + ORD
                + DASH
                + DAY.format("d2")
                + ORD
                + r"\s*(?:of\s+)?"
                + mon2
                + r"\s*,?\s*"
                + YEAR,
                flags,
            ),
            "drange",
        ),
        # "3rd of May 2024", "3 May 2024", "03-May-2024"
        (
            re.compile(
                LB + DAY.format("d") + ORD + r"(?:\s+of\s+|" + SEP + r")" + mon1 + r"\s*[\s\-./,]*" + YEAR,
                flags,
            ),
            "dmy",
        ),
        (
            re.compile(LB + DAY.format("d") + ORD + r"(?:\s+of\s+|[\-/])" + mon1 + r"[\-/]" + Y2, flags),
            "dmy",
        ),
        # "May 3, 2024", "May 3rd 2024", "May-03-2024"
        (
            re.compile(LB + mon1 + SEP + DAY.format("d") + ORD + r"\s*[\s\-./,]*" + YEAR, flags),
            "mdy",
        ),
        (re.compile(LB + mon1 + r"[\-/]" + DAY.format("d") + r"[\-/]" + Y2, flags), "mdy"),
        # year first
        (
            re.compile(
                r"(?<![\w.\-/])(?P<y>\d{4})(?P<s>[-/.])(?P<m>\d{1,2})(?P=s)(?P<d>\d{1,2})(?![\d]|[./-]\d)",
            ),
            "ymd",
        ),
        # all numeric, year last
        (
            re.compile(
                r"(?<![\w.\-/])(?P<a>\d{1,2})(?P<s>[-/.])(?P<b>\d{1,2})(?P=s)(?P<y>\d{4}|\d{2})(?![\d]|[./-]\d)",
            ),
            "numeric",
        ),
    ]


PATTERNS = _patterns()


def _month(token: str) -> int:
    return MONTHS[token.lower()[:3]]


def _build(kind: str, match: re.Match) -> list[tuple[int, int, int]]:
    """Return the (year, month, day) values for one match (empty when impossible)."""
    group = match.groupdict()
    if kind in ("mrange", "drange"):
        year, month = int(group["y"]), _month(group["mon"])
        return [(year, month, int(group["d1"])), (year, month, int(group["d2"]))]
    if kind in ("dmy", "mdy"):
        return [(_year2(group["y"]), _month(group["mon"]), int(group["d"]))]
    if kind == "ymd":
        return [(int(group["y"]), int(group["m"]), int(group["d"]))]
    first, second = int(group["a"]), int(group["b"])
    year = _year2(group["y"])
    if group["s"] == "/":
        month, day = (second, first) if first > 12 else (first, second)
    elif len(group["y"]) != 4:
        return []
    else:
        month, day = second, first
    return [(year, month, day)]


def extract(text: str) -> list[str]:
    """Return the normalised dates and times found in `text`."""
    used: list[tuple[int, int]] = []
    found: list[tuple[int, str]] = []
    for pattern, kind in PATTERNS:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < b and a < end for a, b in used):
                continue
            dates = _build(kind, match)
            if not dates or not all(_valid(*d) for d in dates):
                continue
            suffix = ""
            if len(dates) == 1:
                suffix, end = _time_suffix(text, end)
                if any(start < b and a < end for a, b in used):
                    suffix, end = "", match.end()
            used.append((start, end))
            for y, m, d in dates:
                found.append((start, f"{y:04d}-{m:02d}-{d:02d}{suffix}"))
    return [item for _, item in sorted(found)]
