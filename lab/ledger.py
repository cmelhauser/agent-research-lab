"""Per-agent append-only ledger (agents/<name>/ledger.jsonl), committed to git.

The ledger is the source of truth for an agent's lifecycle status, lineage,
eval-suite locks, and every eval run. It lives in git (not a local database)
so runs on the Mac and in cloud sessions all count toward the same trial
total. `.gitattributes` merges it with `merge=union`; replay sorts by
timestamp, so interleaved lines from different branches stay consistent.
"""

from __future__ import annotations

import fcntl
import json
import os
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from lab.errors import LabError

LEDGER = "ledger.jsonl"
STATUSES = ("draft", "training", "candidate", "promoted", "deployed", "retired")

# Allowed status changes. Passing evals makes an agent a candidate; promotion (lab/promotion.py) needs
# the latest eval to have passed on committed code under the current eval lock, a passing red-team
# review of that trial and a note; `deployed` is reserved for a future `lab deploy` and no command sets
# it yet; anything can be retired.
TRANSITIONS = {
    "draft": {"training", "candidate", "retired"},
    "training": {"training", "candidate", "retired"},
    "candidate": {"training", "candidate", "promoted", "retired"},
    "promoted": {"training", "deployed", "retired"},
    "deployed": {"promoted", "retired"},
    "retired": set(),
}


def _now() -> str:
    """The current UTC time as an ISO string with microseconds."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def run_env() -> str:
    """Where this process runs: "cloud" for Claude Code cloud sessions, else "local".

    LAB_ENV overrides the detection. Recorded instead of the hostname so the
    committed ledger doesn't leak machine names.
    """
    if "LAB_ENV" in os.environ:
        return os.environ["LAB_ENV"]
    return "cloud" if os.environ.get("CLAUDE_CODE_REMOTE") == "true" else "local"


@dataclass
class AgentState:
    """An agent's current state, rebuilt by replaying its ledger."""

    name: str
    status: str = "draft"
    parent: str | None = None
    evals_sha256: str | None = None
    evals: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    holdouts: list[dict] = field(default_factory=list)
    train_run: dict | None = None
    events: list[dict] = field(default_factory=list)

    @property
    def trial_count(self) -> int:
        """Every eval ever run. Overfitting-adjusted metrics depend on this."""
        return len(self.evals)

    @property
    def latest_eval(self) -> dict | None:
        """Most recent eval record, if any."""
        return self.evals[-1] if self.evals else None


class Ledger:
    """Reads and appends one agent's ledger.jsonl."""

    def __init__(self, agent_dir: Path):
        """The ledger of the agent in `agent_dir`."""
        self.agent_dir = agent_dir
        self.path = agent_dir / LEDGER

    def append(self, record_type: str, **data) -> dict:
        """Append one record under an exclusive file lock and fsync it."""
        record = {
            "ts": _now(),
            "type": record_type,
            "actor": os.environ.get("LAB_ACTOR", "user"),
            "env": run_env(),
            **data,
        }
        line = json.dumps(record, sort_keys=True) + "\n"
        with self.path.open("a", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
        return record

    def records(self) -> list[dict]:
        """All records, sorted by timestamp."""
        if not self.path.exists():
            return []
        out = []
        for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise LabError(f"{self.path}:{n}: corrupt ledger line ({e})") from e
        return sorted(out, key=lambda r: r["ts"])

    def state(self) -> AgentState:
        """Replay the ledger into an AgentState."""
        state = AgentState(name=self.agent_dir.name)
        for r in self.records():
            kind = r["type"]
            if kind == "registered":
                state.parent = r.get("parent")
            elif kind == "status":
                state.status = r["status"]
            elif kind == "evals_locked":
                state.evals_sha256 = r["sha256"]
            elif kind == "eval":
                state.evals.append(r)
            elif kind == "review":
                state.reviews.append(r)
            elif kind == "holdout":
                state.holdouts.append(r)
            elif kind == "train_started":
                state.train_run = r
            elif kind == "train_finished":
                state.train_run = None
            state.events.append(r)
        return state

    def ensure_registered(self, parent: str | None = None) -> None:
        """Write a `registered` record if there isn't one yet."""
        if not any(r["type"] == "registered" for r in self.records()):
            self.append("registered", parent=parent)

    def set_status(self, status: str, detail: str | None = None) -> None:
        """Change lifecycle status, enforcing TRANSITIONS."""
        if status not in STATUSES:
            raise LabError(f"unknown status {status!r}")
        current = self.state().status
        if status not in TRANSITIONS[current]:
            raise LabError(f"{self.agent_dir.name}: cannot go from {current} to {status}")
        self.append("status", status=status, detail=detail)
