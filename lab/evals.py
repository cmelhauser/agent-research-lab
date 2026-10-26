"""Run an agent's eval suite and produce a scorecard.

Each agent provides agents/<name>/evals/run.py with:

    def evaluate(agent_dir: pathlib.Path) -> dict[str, float]

It runs in a separate, isolated interpreter (`python -I`) with a timeout, so
a broken or hanging agent can't crash the lab or touch its state. The
returned metrics are checked against the spec's acceptance criteria.
"""

from __future__ import annotations

import json
import math
import os
import platform
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from lab.errors import LabError
from lab.integrity import verify_evals
from lab.ledger import LEDGER
from lab.spec import AgentSpec

WORKER = Path(__file__).with_name("_eval_worker.py")
RUNS = "runs"
# What the agent's code sees when it is scored: no exchange keys, tokens or live-trading switches.
WORKER_ENV = frozenset(
    {
        "PATH",
        "HOME",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "LAB_DATA_DIR",
        "LAB_ACTOR",
        "LAB_ENV",
        "LAB_PLAN",
        "VIRTUAL_ENV",
    }
)


def _git(cwd: Path, *args: str) -> str:
    """Run a git command in `cwd` and return its trimmed output."""
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def git_sha(agent_dir: Path) -> str | None:
    """HEAD commit, suffixed -dirty if the agent's code has uncommitted changes.

    The agent's own run records (runs/, ledger.jsonl) don't count as changes.
    Returns None outside a git repository.
    """
    try:
        sha = _git(agent_dir, "rev-parse", "--short", "HEAD")
        dirty = _git(
            agent_dir,
            "status",
            "--porcelain",
            "--",
            ".",
            f":(exclude){RUNS}",
            f":(exclude){LEDGER}",
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return f"{sha}-dirty" if dirty else sha


def validate_metrics(metrics: object) -> dict[str, float]:
    """Metrics must be a dict of name -> finite number."""
    if not isinstance(metrics, dict):
        raise LabError(f"evaluate() must return a dict, got {type(metrics).__name__}")
    clean = {}
    for name, value in metrics.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LabError(f"metric {name!r} must be a number, got {value!r}")
        if not math.isfinite(value):
            raise LabError(f"metric {name!r} is not finite ({value})")
        clean[str(name)] = float(value)
    return clean


def collect_metrics(agent_dir: Path, timeout_s: int) -> dict[str, float]:
    """Run evals/run.py in a subprocess and return its validated metrics."""
    if not (agent_dir / "evals" / "run.py").exists():
        raise LabError(f"{agent_dir / 'evals' / 'run.py'} not found; every agent needs one")
    with tempfile.TemporaryDirectory() as tmp:
        result_path = Path(tmp) / "result.json"
        cmd = [sys.executable, "-I", str(WORKER), str(agent_dir), str(result_path)]
        env = {k: v for k, v in os.environ.items() if k in WORKER_ENV}  # the agent's code gets no keys
        try:
            proc = subprocess.run(
                cmd,
                cwd=agent_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
        except subprocess.TimeoutExpired as e:
            raise LabError(f"{agent_dir.name}: eval timed out after {timeout_s}s") from e
        if not result_path.exists():
            raise LabError(
                f"{agent_dir.name}: eval process died (exit {proc.returncode}):\n{proc.stderr[-2000:]}"
            )
        result = json.loads(result_path.read_text(encoding="utf-8"))
    if not result["ok"]:
        raise LabError(f"{agent_dir.name}: evals/run.py raised:\n{result['error']}")
    return validate_metrics(result["metrics"])


def run_eval(spec: AgentSpec, locked_sha256: str | None, trial: int) -> dict:
    """Verify the eval lock, run the suite, and build a scorecard."""
    evals_sha256 = verify_evals(spec.path, locked_sha256)
    started = time.monotonic()
    metrics = collect_metrics(spec.path, spec.eval_timeout_s)
    criteria = [
        {
            "criterion": str(c),
            "value": metrics.get(c.metric),
            "passed": c.check(metrics.get(c.metric)),
        }
        for c in spec.acceptance
    ]
    return {
        "agent": spec.name,
        "trial": trial,
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(spec.path),
        "evals_sha256": evals_sha256,
        "python": platform.python_version(),
        "duration_s": round(time.monotonic() - started, 3),
        "primary_metric": spec.primary_metric,
        "metrics": metrics,
        "criteria": criteria,
        "passed": all(c["passed"] for c in criteria),
    }


def write_scorecard(spec: AgentSpec, scorecard: dict) -> Path:
    """Save the scorecard under runs/ with a collision-proof name."""
    runs = spec.path / RUNS
    runs.mkdir(exist_ok=True)
    stamp = scorecard["timestamp"].replace(":", "").replace("+0000", "Z")
    out = runs / f"{stamp}-{uuid.uuid4().hex[:8]}-eval.json"
    out.write_text(json.dumps(scorecard, indent=2) + "\n", encoding="utf-8")
    return out
