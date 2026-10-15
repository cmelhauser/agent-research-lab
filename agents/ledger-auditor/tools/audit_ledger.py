"""Ledger auditor: checks a ledger.jsonl text against the lab's lifecycle rules."""

import itertools
import json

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

ALLOWED = {
    "draft": {"training", "candidate", "retired"},
    "training": {"training", "candidate", "retired"},
    "candidate": {"training", "candidate", "promoted", "retired"},
    "promoted": {"training", "deployed", "retired"},
    "deployed": {"promoted", "retired"},
    "retired": set(),
}


def _key(record: dict) -> str:
    ts = record["ts"]
    return ts if isinstance(ts, str) else json.dumps(ts, sort_keys=True)


def _parse(text: str, issues: set) -> list[dict]:
    records = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            issues.add("bad_json")
            continue
        if not isinstance(record, dict):
            issues.add("bad_json")
            continue
        if "ts" not in record or "type" not in record:
            issues.add("missing_field")
            continue
        if not isinstance(record["type"], str) or record["type"] not in TYPES:
            issues.add("unknown_type")
            continue
        records.append(record)
    return records


def _is_trial(value, trial) -> bool:
    return not isinstance(value, bool) and not isinstance(trial, bool) and value == trial


class _State:
    """Replay state for the lifecycle checks."""

    def __init__(self, issues: set):
        self.issues = issues
        self.account = "draft"
        self.locked = False
        self.evals: list[dict] = []
        self.reviews: list[dict] = []
        self.open_run = False
        self.holdouts = 0

    def status(self, record: dict) -> None:
        target = record.get("status")
        if not isinstance(target, str) or target not in ALLOWED:
            self.issues.add("unknown_status")
            return
        if target not in ALLOWED[self.account]:
            self.issues.add(f"illegal_transition:{self.account}->{target}")
        if target == "promoted" and not self._promotable():
            self.issues.add("promoted_without_pass")
        self.account = target

    def _promotable(self) -> bool:
        if not self.evals:
            return False
        latest = self.evals[-1]
        if latest.get("passed") is not True:
            return False
        trial = latest.get("trial")
        if "trial" not in latest:
            return False
        return any(
            r.get("verdict") == "pass" and "after_trial" in r and _is_trial(r["after_trial"], trial)
            for r in self.reviews
        )

    def eval(self, record: dict) -> None:
        if not self.locked:
            self.issues.add("eval_before_lock")
        self.evals.append(record)
        trials = [e.get("trial") for e in self.evals]
        expected = list(range(1, len(trials) + 1))
        if not all(_is_trial(a, b) for a, b in zip(trials, expected, strict=True)):
            self.issues.add("trial_gap")

    def review(self, record: dict) -> None:
        after = record.get("after_trial")
        if not any("trial" in e and _is_trial(after, e["trial"]) for e in self.evals):
            self.issues.add("review_unknown_trial")
        self.reviews.append(record)

    def train_started(self) -> None:
        if self.open_run:
            self.issues.add("train_started_while_open")
        self.open_run = True

    def train_finished(self) -> None:
        if not self.open_run:
            self.issues.add("train_finished_without_start")
        self.open_run = False

    def holdout(self) -> None:
        self.holdouts += 1
        if self.holdouts > 1:
            self.issues.add("holdout_twice")


def audit_ledger(text: str) -> list[str]:
    """Return the sorted unique finding codes for a ledger.jsonl text."""
    issues: set[str] = set()
    records = _parse(text, issues)
    keys = [_key(r) for r in records]
    if any(a > b for a, b in itertools.pairwise(keys)):
        issues.add("not_chronological")
    records = sorted(records, key=_key)
    if records and records[0]["type"] != "registered":
        issues.add("missing_registration")
    state = _State(issues)
    for record in records:
        kind = record["type"]
        if kind == "status":
            state.status(record)
        elif kind == "evals_locked":
            state.locked = True
        elif kind == "eval":
            state.eval(record)
        elif kind == "review":
            state.review(record)
        elif kind == "train_started":
            state.train_started()
        elif kind == "train_finished":
            state.train_finished()
        elif kind == "holdout":
            state.holdout()
    return sorted(issues)
