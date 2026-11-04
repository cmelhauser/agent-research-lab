"""Watchdog for the two hourly launchd jobs (paper trading and the recorder).

launchd came back without them after reboots (2026-10-29 and 2026-11-04) and nobody noticed for days, which
cost recorder snapshots that cannot be backfilled. This check says so loudly. The decision logic is pure; the
command passes in `launchctl` and the notifier so tests never touch the system.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

LABELS = {"paper": "com.agent-research-lab.paper", "record": "com.agent-research-lab.record"}
LOGS = {"paper": "data/logs/paper.log", "record": "data/logs/record.log"}
MAX_LOG_AGE_HOURS = 3.0  # both jobs run hourly, so three hours without a write means missed runs


class Finding(NamedTuple):
    """One thing wrong with one job."""

    job: str
    problem: str
    fixable: bool  # a job that is not loaded can be bootstrapped again; a stale log needs a human


def loaded_labels(listing: str) -> set[str]:
    """Labels present in the output of `launchctl list` (the label is its last column)."""
    return {line.split()[-1] for line in listing.splitlines() if line.strip()}


def inspect(listing: str, log_ages_hours: dict[str, float | None]) -> list[Finding]:
    """Findings for each job: not loaded, or loaded but its log is missing or older than the limit."""
    present = loaded_labels(listing)
    found = []
    for job, label in LABELS.items():
        age = log_ages_hours.get(job)
        if label not in present:
            found.append(Finding(job, f"{label} is not loaded in launchd", True))
        elif age is None:
            found.append(Finding(job, f"{LOGS[job]} does not exist", False))
        elif age > MAX_LOG_AGE_HOURS:
            found.append(Finding(job, f"{LOGS[job]} was last written {age:.1f} hours ago", False))
    return found


def log_ages(root: Path, moment: float) -> dict[str, float | None]:
    """Hours since each job's log was last written (None when the file is missing)."""
    ages: dict[str, float | None] = {}
    for job, name in LOGS.items():
        path = root / name
        ages[job] = (moment - path.stat().st_mtime) / 3600 if path.is_file() else None
    return ages


def heal(
    found: list[Finding], agents_dir: Path, domain: str, launchctl: Callable[[list[str]], tuple[int, str]]
) -> tuple[list[str], set[str]]:
    """Bootstrap each unloaded job whose plist exists; return one line per job and the jobs now loaded."""
    done, fixed = [], set()
    for item in found:
        if not item.fixable:
            continue
        plist = agents_dir / f"{LABELS[item.job]}.plist"
        if not plist.is_file():
            done.append(f"{item.job}: {plist} is missing, run scripts/install-{_installer(item.job)}.sh")
            continue
        code, out = launchctl(["bootstrap", domain, str(plist)])
        if code == 0:
            fixed.add(item.job)
        done.append(f"{item.job}: reloaded" if code == 0 else f"{item.job}: reload failed ({out.strip()})")
    return done, fixed


def _installer(job: str) -> str:
    """Name of the install script for a job."""
    return "paper" if job == "paper" else "recorder"


def watchdog_text(found: list[Finding], healed: list[str]) -> str:
    """Report text: all clear, or each finding followed by what was done about it."""
    if not found:
        return "watchdog: both hourly jobs are loaded and writing their logs"
    lines = [f"WATCHDOG {item.job}: {item.problem}" for item in found]
    return "\n".join(lines + [f"  {line}" for line in healed])


def now_seconds() -> float:
    """Current time in seconds (a seam for tests)."""
    return time.time()
