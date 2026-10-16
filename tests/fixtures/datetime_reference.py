"""Reference date and time extractor: one ordered set of patterns, then validation and normalisation."""

import re
from datetime import date

MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
MONTH_WORDS = {name: i + 1 for i, name in enumerate(MONTHS)}
MONTH_WORDS |= {name[:3]: i + 1 for i, name in enumerate(MONTHS)} | {"sept": 9}
OFFSETS = {
    "utc": "+00:00",
    "gmt": "+00:00",
    "z": "+00:00",
    "est": "-05:00",
    "edt": "-04:00",
    "cst": "-06:00",
    "cdt": "-05:00",
    "mst": "-07:00",
    "mdt": "-06:00",
    "pst": "-08:00",
    "pdt": "-07:00",
    "cet": "+01:00",
    "cest": "+02:00",
}
MONTH = r"(?P<mon>[A-Za-z]{3,9})\.?"
ORD = r"(?:st|nd|rd|th)?"
WEEKDAY = r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s+)?"
END = r"(?:(?!\w)|(?=T\d))"
START = r"(?<![\w.])"

DATE_PATTERNS = [
    ("range_us", rf"{MONTH}\s+(?P<d1>\d{{1,2}})-(?P<d2>\d{{1,2}}),?\s+(?P<y>\d{{4}})"),
    ("range_eu", rf"(?P<d1>\d{{1,2}})-(?P<d2>\d{{1,2}})\s+{MONTH},?\s+(?P<y>\d{{4}})"),
    ("us_long", rf"{MONTH}\s+(?P<d>\d{{1,2}}){ORD},?\s+(?P<y>\d{{4}})"),
    ("eu_long", rf"(?P<d>\d{{1,2}}){ORD}\s+(?:of\s+)?{MONTH},?\s+(?P<y>\d{{4}})"),
    ("hyphen", r"(?P<d>\d{1,2})-(?P<mon>[A-Za-z]{3})-(?P<y>\d{4}|\d{2})"),
    ("iso", r"(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})"),
    ("ymd", r"(?P<y>\d{4})[/.](?P<m>\d{2})[/.](?P<d>\d{2})"),
    ("dot", r"(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4}|\d{2})"),
    ("slash", r"(?P<a>\d{1,2})/(?P<b>\d{1,2})/(?P<y>\d{4}|\d{2})"),
]
TIME = (
    r"(?:T|,?\s+at\s+|\s+@\s+|,\s+|\s+)(?P<h>\d{1,2})(?::(?P<mi>\d{2})(?::(?P<s>\d{2}))?)?"
    r"(?:\s?(?P<ap>[AaPp][Mm]))?"
    r"(?:\s?(?P<tz>Z|UTC|GMT|[ECMP][SD]T|CEST|CET|[+-]\d{2}:?\d{2}))?"
)


def year_of(text: str) -> int:
    """Four-digit years as written; two-digit years 00-69 mean 2000-2069 and 70-99 mean 1970-1999."""
    if len(text) == 4:
        return int(text)
    value = int(text)
    return 2000 + value if value < 70 else 1900 + value


def month_of(word: str) -> int | None:
    """A month number from a (possibly abbreviated) name, or None."""
    return MONTH_WORDS.get(word.lower())


def resolve(kind: str, g: dict) -> list[date] | None:
    """The date(s) a match stands for, or None when impossible."""
    try:
        if kind.startswith("range"):
            month = month_of(g["mon"])
            return [date(int(g["y"]), month, int(g[k])) for k in ("d1", "d2")] if month else None
        if kind in {"us_long", "eu_long", "hyphen"}:
            month = month_of(g["mon"])
            return [date(year_of(g["y"]), month, int(g["d"]))] if month else None
        if kind == "slash":
            a, b = int(g["a"]), int(g["b"])
            month, day = (b, a) if a > 12 else (a, b)
            return [date(year_of(g["y"]), month, day)]
        return [date(year_of(g["y"]), int(g["m"]), int(g["d"]))]
    except ValueError:
        return None


def clock(g: dict) -> str | None:
    """The normalised 'THH:MM[:SS]+offset' for a matched time, or None when it is not a time."""
    if g["h"] is None or (g["mi"] is None and g["ap"] is None):
        return None
    hour, minute = int(g["h"]), int(g["mi"] or 0)
    if g["ap"]:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if g["ap"].lower() == "pm" else 0)
    if hour > 23 or minute > 59 or (g["s"] is not None and int(g["s"]) > 59):
        return None
    out = f"T{hour:02d}:{minute:02d}" + (f":{g['s']}" if g["s"] else "")
    zone = g["tz"]
    if zone:
        if zone[0] in "+-":
            digits = zone.replace(":", "")
            out += f"{zone[0]}{digits[1:3]}:{digits[3:5]}"
        else:
            out += OFFSETS[zone.lower()]
    return out


COMPILED = [(kind, re.compile(rf"{WEEKDAY}{START}{pattern}{END}")) for kind, pattern in DATE_PATTERNS]
TIME_RE = re.compile(TIME)


def next_match(text: str, position: int):
    """The earliest date match at or after `position` (the first pattern wins a tie)."""
    candidates = [(m, kind) for kind, pattern in COMPILED if (m := pattern.search(text, position))]
    return min(candidates, key=lambda found: found[0].start(), default=None)


def extract(text: str) -> list[str]:
    """Normalised dates and times found in `text`."""
    found: list[str] = []
    position = 0
    while position < len(text):
        best = next_match(text, position)
        if best is None:
            break
        match, kind = best
        dates = resolve(kind, match.groupdict())
        position = match.end()
        if not dates:
            continue
        values = [d.isoformat() for d in dates]
        if len(values) == 1:
            tail = TIME_RE.match(text, position)
            suffix = clock(tail.groupdict()) if tail else None
            if suffix:
                values[0] += suffix
                position = tail.end()
        found += values
    return found
