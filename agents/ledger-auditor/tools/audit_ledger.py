"""Baseline ledger auditor: only notices lines that are not valid JSON and evals before a lock."""

import json


def audit_ledger(text: str) -> list[str]:
    """Return finding codes for a ledger.jsonl text."""
    issues = set()
    locked = False
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            issues.add("bad_json")
            continue
        if record.get("type") == "evals_locked":
            locked = True
        if record.get("type") == "eval" and not locked:
            issues.add("eval_before_lock")
    return sorted(issues)
