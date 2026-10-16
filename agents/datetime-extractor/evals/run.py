"""Eval suite for datetime-extractor: does the tool find and normalise the dates and times in hidden texts?

Texts are built from many date formats, time formats and time zones, mixed with distractors (version numbers,
phone numbers, fractions, impossible dates) that must not be returned. Each text is scored by precision and
recall of the returned list against the gold list, compared as a multiset.
"""

# pylint: disable=broad-exception-caught
import importlib.util
import random
import signal
from collections import Counter
from datetime import date
from pathlib import Path

CALL_TIMEOUT_S = 2.0
MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
ABBR = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
OFFSETS = {
    "UTC": "+00:00",
    "GMT": "+00:00",
    "EST": "-05:00",
    "EDT": "-04:00",
    "CST": "-06:00",
    "CDT": "-05:00",
    "MST": "-07:00",
    "MDT": "-06:00",
    "PST": "-08:00",
    "PDT": "-07:00",
    "CET": "+01:00",
    "CEST": "+02:00",
}
NUMERIC_ZONES = [("+02:00", "+02:00"), ("-0500", "-05:00"), ("+0530", "+05:30"), ("-08:00", "-08:00")]
DISTRACTORS = [
    "Version v1.2.3 shipped.",
    "Call 555-123-4567 for help.",
    "Add 3/4 cup of flour.",
    "The price is $1,234.56 today.",
    "The server is 192.168.1.1 on the lab network.",
    "In 2024 we grew a lot.",
    "Every May we hold a sale.",
    "The value 2024-13-45 is not valid.",
    "Feb 30, 2024 does not exist.",
    "31/04/2024 is not a real date.",
    "Be there at 14:30 sharp.",
    "Pi is about 3.14159.",
    "See chapter 3-5 for details.",
    "Room 12.4.2 is on the left.",
    "It runs 1.5x faster than before.",
    "Order 4521-77 shipped.",
]
SENTENCES = [
    "The meeting is on {x}.",
    "Invoice dated {x} was paid late.",
    "Please reply before {x}, thanks.",
    "Logged at {x}: service restarted.",
    "Nothing changed from {x}.",
    "(see {x})",
    "Deadline: {x}",
]


def ordinal(day: int) -> str:
    """3 -> 3rd."""
    if 10 <= day % 100 <= 20:
        return f"{day}th"
    return f"{day}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(day % 10, 'th') }"


def pad(n: int, rng: random.Random) -> str:
    """A number written with or without a leading zero."""
    return f"{n:02d}" if rng.random() < 0.5 else str(n)


def month_name(d: date, rng: random.Random) -> str:
    """The month, in full or abbreviated (Sept and trailing full stops included)."""
    if rng.random() < 0.5:
        return MONTHS[d.month - 1]
    abbr = ABBR[d.month - 1]
    if d.month == 9 and rng.random() < 0.4:
        abbr = "Sept"
    return abbr + ("." if abbr != "May" and rng.random() < 0.3 else "")


def fam_iso(d, _rng):
    return f"{d:%Y-%m-%d}", [d]


def fam_us_slash(d, rng):
    return f"{pad(d.month, rng)}/{pad(d.day, rng)}/{d.year}", [d]


def fam_eu_slash(d, _rng):
    return f"{d.day:02d}/{d.month:02d}/{d.year}", [d]  # only used for days above 12


def fam_eu_dot(d, rng):
    return f"{pad(d.day, rng)}.{pad(d.month, rng)}.{d.year}", [d]


def fam_ymd_slash(d, _rng):
    return f"{d.year}/{d.month:02d}/{d.day:02d}", [d]


def fam_ymd_dot(d, _rng):
    return f"{d.year}.{d.month:02d}.{d.day:02d}", [d]


def fam_us_two(d, _rng):
    return f"{d.month:02d}/{d.day:02d}/{d.year % 100:02d}", [d]


def fam_eu_dot_two(d, _rng):
    return f"{d.day:02d}.{d.month:02d}.{d.year % 100:02d}", [d]


def fam_us_long(d, rng):
    day = ordinal(d.day) if rng.random() < 0.4 else str(d.day)
    comma = "," if rng.random() < 0.8 else ""
    return f"{month_name(d, rng)} {day}{comma} {d.year}", [d]


def fam_eu_long(d, rng):
    if rng.random() < 0.3:
        return f"{ordinal(d.day)} of {MONTHS[d.month - 1]}, {d.year}", [d]
    comma = "," if rng.random() < 0.3 else ""
    return f"{d.day} {month_name(d, rng)}{comma} {d.year}", [d]


def fam_hyphen_name(d, rng):
    year = f"{d.year}" if rng.random() < 0.5 else f"{d.year % 100:02d}"
    return f"{pad(d.day, rng)}-{ABBR[d.month - 1]}-{year}", [d]


def fam_weekday(d, rng):
    name = WEEKDAYS[d.weekday()]
    name = name if rng.random() < 0.5 else name[:3]
    inner, golds = (fam_us_long if rng.random() < 0.5 else fam_eu_long)(d, rng)
    return f"{name}, {inner}", golds


def fam_range_us(d, rng):
    last = date(d.year, d.month, min(28, d.day + rng.randint(1, 5)))
    first = date(d.year, d.month, min(d.day, last.day - 1))
    return f"{month_name(d, rng)} {first.day}-{last.day}, {d.year}", [first, last]


def fam_range_eu(d, rng):
    last = date(d.year, d.month, min(28, d.day + rng.randint(1, 5)))
    first = date(d.year, d.month, min(d.day, last.day - 1))
    return f"{first.day}-{last.day} {month_name(d, rng)} {d.year}", [first, last]


# (function, needs a day above 12, needs a year in 1970..2069, supports a time, kind)
FAMILIES = [
    (fam_iso, False, False, True),
    (fam_us_slash, False, False, True),
    (fam_eu_slash, True, False, True),
    (fam_eu_dot, False, False, True),
    (fam_ymd_slash, False, False, True),
    (fam_ymd_dot, False, False, True),
    (fam_us_two, False, True, True),
    (fam_eu_dot_two, False, True, True),
    (fam_us_long, False, False, True),
    (fam_eu_long, False, False, True),
    (fam_hyphen_name, False, True, True),
    (fam_weekday, False, False, True),
    (fam_range_us, False, False, False),
    (fam_range_eu, False, False, False),
]


def random_date(rng: random.Random, need_big_day: bool, two_digit_year: bool) -> date:
    """A valid date (day 13..28 when the format needs it)."""
    year = rng.randint(1970, 2069) if two_digit_year else rng.randint(1985, 2049)
    return date(year, rng.randint(1, 12), rng.randint(13, 28) if need_big_day else rng.randint(1, 28))


def zone_suffix(rng: random.Random, attached: bool) -> tuple[str, str]:
    """(text, offset) for a time zone written after a time."""
    if rng.random() < 0.5:
        name = rng.choice(sorted(OFFSETS))
        return " " + name, OFFSETS[name]
    text, offset = rng.choice(NUMERIC_ZONES)
    return (text if attached else " " + text), offset


def time_text(rng: random.Random, iso: bool) -> tuple[str, str]:
    """(text to append to the date, normalised suffix like T14:30:15-05:00)."""
    hour, minute, second = rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59)
    with_seconds = rng.random() < 0.3
    zone, offset = ("", "")
    if iso and rng.random() < 0.5:
        stamp = f"T{hour:02d}:{minute:02d}" + (f":{second:02d}" if with_seconds else "")
        if rng.random() < 0.6:
            zone, offset = ("Z", "+00:00") if rng.random() < 0.4 else zone_suffix(rng, True)
        return stamp + zone, f"T{hour:02d}:{minute:02d}" + (f":{second:02d}" if with_seconds else "") + offset
    connector = rng.choice([" ", ", ", " at ", " @ "])
    if rng.random() < 0.5:
        clock = f"{hour:02d}:{minute:02d}" + (f":{second:02d}" if with_seconds else "")
        norm = f"T{clock}"
    else:
        h12 = hour % 12 or 12
        half = ("AM", "PM", "am", "pm")[(hour >= 12) * 1 + 2 * (rng.random() < 0.5)]
        gap = " " if rng.random() < 0.6 else ""
        if rng.random() < 0.3:
            minute = 0
            clock, norm = f"{h12}{gap}{half}", f"T{hour:02d}:00"
        else:
            clock, norm = f"{h12}:{minute:02d}{gap}{half}", f"T{hour:02d}:{minute:02d}"
    if rng.random() < 0.5:
        zone, offset = zone_suffix(rng, False)
    return connector + clock + zone, norm + offset


def render(rng: random.Random, index: int) -> tuple[str, list[str]]:
    """One date expression (cycling through the families) and its gold values."""
    func, big_day, two_digit, timed = FAMILIES[index % len(FAMILIES)]
    d = random_date(rng, big_day, two_digit)
    text, dates = func(d, rng)
    golds = [f"{x:%Y-%m-%d}" for x in dates]
    if timed and rng.random() < 0.45:
        extra, norm = time_text(rng, func is fam_iso)
        text += extra
        golds = [golds[0] + norm]
    return text, golds


def build_text(rng: random.Random, index: int, kind: str) -> dict:
    """A hidden text: dates, distractors, or both."""
    parts, golds = [], []
    if kind in {"dates", "mixed"}:
        for k in range(rng.randint(1, 3) if kind == "dates" else 1):
            text, gold = render(rng, index + k * 5)
            parts.append(rng.choice(SENTENCES).format(x=text))
            golds += gold
    if kind in {"distractors", "mixed"}:
        parts += rng.sample(DISTRACTORS, 2 if kind == "distractors" else 1)
    rng.shuffle(parts)
    return {"text": " ".join(parts), "gold": sorted(golds), "kind": kind}


def cases() -> list[dict]:
    """About 160 hidden texts, built deterministically."""
    rng = random.Random("datetime-extractor-v1")
    plan = ["dates"] * 112 + ["distractors"] * 20 + ["mixed"] * 28
    return [build_text(rng, i, kind) for i, kind in enumerate(plan)]


def score_text(predicted: list[str], gold: list[str]) -> tuple[float, float, float, bool]:
    """(precision, recall, f1, exact) comparing the lists as multisets."""
    got, want = Counter(predicted), Counter(gold)
    hits = sum((got & want).values())
    precision = hits / len(predicted) if predicted else float(not gold)
    recall = hits / len(gold) if gold else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1, got == want


class SlowError(Exception):
    """A call took too long."""


def alarm(_signum, _frame):
    raise SlowError


def call(extract, text: str) -> list[str]:
    """The tool's list for `text`; anything unusable (a crash, a slow call, a wrong type) is an empty list."""
    previous = signal.signal(signal.SIGALRM, alarm)
    signal.setitimer(signal.ITIMER_REAL, CALL_TIMEOUT_S)
    try:
        result = extract(text)
        if isinstance(result, list) and all(isinstance(x, str) for x in result):
            return list(result)
    except Exception:
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    return []


def load_tool(agent_dir: Path):
    """The agent's extract function."""
    path = agent_dir / "tools" / "extract.py"
    spec = importlib.util.spec_from_file_location("datetime_extractor_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.extract


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Mean precision, recall and F1 over the hidden texts, and the share answered exactly."""
    extract = load_tool(agent_dir)
    scores = [score_text(call(extract, c["text"]), c["gold"]) for c in cases()]
    n = len(scores)
    return {
        "f1": sum(s[2] for s in scores) / n,
        "precision": sum(s[0] for s in scores) / n,
        "recall": sum(s[1] for s in scores) / n,
        "exact_match": sum(s[3] for s in scores) / n,
        "cases": float(n),
    }
