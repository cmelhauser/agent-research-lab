"""Holdout rule v2 in code: the write-ahead record, the family-level refusal and the bootstrap condition.

Rule: docs/research/preregistration-holdout-rule-v2.md. A holdout command claims its family before computing
anything (so a crash cannot leave a read holdout unrecorded), a second claim by the same study or family is
refused, and "confirmed (v2)" needs holdout-only evidence including the bootstrap share.
"""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from lab.errors import LabError

RECORDS = Path("docs/research/holdout-records.jsonl")
BLOCK, RESAMPLES, MIN_POSITIVE_SHARE = 20, 2000, 0.80
CONFIRMED, NOT_REJECTED, REJECTED = "confirmed (v2)", "not rejected (v1)", "rejected"


def read_records(root: Path) -> list[dict]:
    """Every row of the holdout records (older rows have no `family`; their `candidate` is used instead)."""
    path = root / RECORDS
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def claim(root: Path, study: str, family: str, candidate: str, confirm: bool) -> str:
    """Refuse a second read, then write the "started" row and return its timestamp.

    A holdout is spent per family, so any earlier row naming the same study, family or candidate refuses.
    """
    if not confirm:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    mine = {study, family, candidate}
    for row in read_records(root):
        if mine & {row.get("study"), row.get("family"), row.get("candidate")}:
            raise LabError(f"the holdout of {family!r} was already run (study {study!r}); see {RECORDS}")
    stamp = datetime.now(UTC).isoformat()
    started = {"study": study, "family": family, "candidate": candidate, "ran_at": stamp}
    append(root, {**started, "state": "started"})
    return stamp


def finish(root: Path, started: dict, outcome: dict) -> None:
    """Append the "finished" row for a claim: the started row's identity plus the outcome."""
    append(root, {**started, **outcome, "state": "finished"})


def append(root: Path, row: dict) -> None:
    """Add one JSON row to the holdout records."""
    path = root / RECORDS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


def positive_share(daily: np.ndarray, seed: int) -> float:
    """The share of 20-day block resamples (2,000; seed from the pre-registration) with a mean above zero."""
    n = len(daily)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n - BLOCK + 1, size=(RESAMPLES, math.ceil(n / BLOCK)))
    sample = daily[(starts[:, :, None] + np.arange(BLOCK)).reshape(RESAMPLES, -1)[:, :n]]
    return float((sample.mean(axis=1) > 0).mean())


def label(sharpe: float, cagr: float, drawdown_ok: bool, share: float, own_conditions: bool = True) -> str:
    """Rule v2: confirmed only with positive Sharpe and CAGR, drawdown no larger, the bootstrap share and the
    study's own conditions; meeting the old conditions without the CAGR or bootstrap is "not rejected"."""
    if sharpe > 0 and cagr > 0 and drawdown_ok and share >= MIN_POSITIVE_SHARE and own_conditions:
        return CONFIRMED
    return NOT_REJECTED if sharpe > 0 and drawdown_ok and own_conditions else REJECTED
