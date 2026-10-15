"""Reference solution for ledger-auditor: proves the suite is solvable. Builders can't read tests/."""

import json
from itertools import pairwise

TRANSITIONS = {
    "draft": {"training", "candidate", "retired"},
    "training": {"training", "candidate", "retired"},
    "candidate": {"training", "candidate", "promoted", "retired"},
    "promoted": {"training", "deployed", "retired"},
    "deployed": {"promoted", "retired"},
    "retired": set(),
}
TYPES = {
    "registered",
    "status",
    "evals_locked",
    "eval",
    "review",
    "train_started",
    "train_finished",
    "holdout",
}


def parse(text: str) -> tuple[list[dict], set[str]]:
    """Valid records in file order, and the issues found while parsing."""
    records, issues = [], set()
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            issues.add("bad_json")
            continue
        if not isinstance(record, dict):
            issues.add("bad_json")
        elif "ts" not in record or "type" not in record:
            issues.add("missing_field")
        elif record["type"] not in TYPES:
            issues.add("unknown_type")
        else:
            records.append(record)
    return records, issues


def lifecycle_issues(records: list[dict]) -> set[str]:
    """Status changes, promotion conditions, registration and the one-shot holdout."""
    issues, current = set(), "draft"
    if records and records[0]["type"] != "registered":
        issues.add("missing_registration")
    for number, record in enumerate(records):
        if record["type"] == "holdout" and any(r["type"] == "holdout" for r in records[:number]):
            issues.add("holdout_twice")
        if record["type"] != "status":
            continue
        target = record.get("status")
        if target not in TRANSITIONS:
            issues.add("unknown_status")
            continue
        if target not in TRANSITIONS[current]:
            issues.add(f"illegal_transition:{current}->{target}")
        if target == "promoted" and not promotion_earned(records[:number]):
            issues.add("promoted_without_pass")
        current = target
    return issues


def promotion_earned(before: list[dict]) -> bool:
    """True if the latest eval before this point passed and was reviewed with a pass."""
    evals = [r for r in before if r["type"] == "eval"]
    if not evals or not evals[-1].get("passed"):
        return False
    trial = evals[-1].get("trial")
    return any(
        r["type"] == "review" and r.get("after_trial") == trial and r.get("verdict") == "pass" for r in before
    )


def evaluation_issues(records: list[dict]) -> set[str]:
    """Locks before evals, consecutive trial numbers, reviews of real trials and training runs."""
    issues, locked, trials, open_run = set(), False, [], False
    for record in records:
        kind = record["type"]
        if kind == "evals_locked":
            locked = True
        elif kind == "eval":
            if not locked:
                issues.add("eval_before_lock")
            trials.append(record.get("trial"))
            if trials != list(range(1, len(trials) + 1)):
                issues.add("trial_gap")
        elif kind == "review" and record.get("after_trial") not in trials:
            issues.add("review_unknown_trial")
        elif kind == "train_started":
            if open_run:
                issues.add("train_started_while_open")
            open_run = True
        elif kind == "train_finished":
            if not open_run:
                issues.add("train_finished_without_start")
            open_run = False
    return issues


def audit_ledger(text: str) -> list[str]:
    """Sorted unique findings for a ledger.jsonl text."""
    records, issues = parse(text)
    if any(a["ts"] > b["ts"] for a, b in pairwise(records)):
        issues.add("not_chronological")
    ordered = sorted(records, key=lambda r: r["ts"])
    return sorted(issues | lifecycle_issues(ordered) | evaluation_issues(ordered))
