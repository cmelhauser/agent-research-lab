"""`lab` command line.

Exit codes: 0 success (for `eval`: criteria passed), 1 eval ran but did not
pass, 2 error.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

import yaml

from lab.budget import Budget
from lab.errors import LabError
from lab.evals import run_eval, write_scorecard
from lab.integrity import hash_evals
from lab.ledger import LEDGER, Ledger
from lab.spec import load_spec

EXIT_OK, EXIT_NOT_PASSED, EXIT_ERROR = 0, 1, 2


def _agent_dir(root: Path, name: str) -> Path:
    return root / "agents" / name


def cmd_list(root: Path, _args: argparse.Namespace) -> int:
    """Print every agent with its status and trial count."""
    for spec_path in sorted((root / "agents").glob("*/spec.yaml")):
        state = Ledger(spec_path.parent).state()
        parent = f"  (from {state.parent})" if state.parent else ""
        print(f"{state.name:30} {state.status:10} trials={state.trial_count}{parent}")
    return EXIT_OK


def cmd_lock_evals(root: Path, args: argparse.Namespace) -> int:
    """Record the eval suite's hash. Evaluator role only."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    ledger.ensure_registered()
    state = ledger.state()
    sha = hash_evals(spec.path)
    if sha == state.evals_sha256:
        print(f"{spec.name}: evals already locked at {sha[:12]}")
        return EXIT_OK
    ledger.append("evals_locked", sha256=sha, previous=state.evals_sha256, note=args.note)
    if state.trial_count:
        print(f"warning: {spec.name} already has {state.trial_count} trials on an earlier suite")
    print(f"{spec.name}: evals locked at {sha[:12]}")
    return EXIT_OK


def cmd_eval(root: Path, args: argparse.Namespace) -> int:
    """Run the eval suite, save a scorecard, and record the trial."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    ledger.ensure_registered()
    state = ledger.state()
    if state.status == "retired":
        raise LabError(f"{spec.name} is retired")

    scorecard = run_eval(spec, state.evals_sha256, trial=state.trial_count + 1)
    out = write_scorecard(spec, scorecard)
    ledger.append(
        "eval",
        scorecard=out.relative_to(spec.path).as_posix(),
        trial=scorecard["trial"],
        passed=scorecard["passed"],
        primary=scorecard["metrics"].get(spec.primary_metric),
        git_sha=scorecard["git_sha"],
        evals_sha256=scorecard["evals_sha256"],
    )
    if scorecard["passed"] and state.status in ("draft", "training"):
        ledger.set_status("candidate", "acceptance criteria passed")

    for c in scorecard["criteria"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['criterion']}  (got {c['value']})")
    verdict = "PASSED" if scorecard["passed"] else "NOT PASSED"
    print(f"{spec.name}: {verdict} (trial {scorecard['trial']}). Scorecard: {out.relative_to(root)}")
    return EXIT_OK if scorecard["passed"] else EXIT_NOT_PASSED


def cmd_clone(root: Path, args: argparse.Namespace) -> int:
    """Copy an agent under a new name, recording lineage."""
    src = load_spec(_agent_dir(root, args.source))
    dst = _agent_dir(root, args.name)
    if dst.exists():
        raise LabError(f"{dst} already exists")
    shutil.copytree(src.path, dst, ignore=shutil.ignore_patterns("runs", "__pycache__", LEDGER))
    spec_path = dst / "spec.yaml"
    raw = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    raw["name"] = args.name
    if args.goal:
        raw["goal"] = args.goal
    spec_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")

    ledger = Ledger(dst)
    ledger.ensure_registered(parent=args.source)
    parent_lock = Ledger(src.path).state().evals_sha256
    if parent_lock and parent_lock == hash_evals(dst):
        ledger.append("evals_locked", sha256=parent_lock, previous=None, note=f"inherited from {args.source}")
    print(f"cloned {args.source} -> {args.name}")
    return EXIT_OK


def cmd_promote(root: Path, args: argparse.Namespace) -> int:
    """Promote a candidate whose latest eval passed on committed code."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    state = ledger.state()
    latest = state.latest_eval
    if latest is None or not latest["passed"]:
        raise LabError(f"{spec.name}: latest eval did not pass; run `lab eval {spec.name}` first")
    if latest["git_sha"] is None or latest["git_sha"].endswith("-dirty"):
        raise LabError(f"{spec.name}: latest passing eval ran on uncommitted code; commit and re-run eval")
    if latest["evals_sha256"] != state.evals_sha256:
        raise LabError(f"{spec.name}: evals were re-locked after the latest eval; re-run eval")
    ledger.set_status("promoted", args.note)
    print(f"{spec.name}: promoted (eval at {latest['git_sha']})")
    return EXIT_OK


def cmd_status(root: Path, args: argparse.Namespace) -> int:
    """Print an agent's status, budget, and latest eval as JSON."""
    spec = load_spec(_agent_dir(root, args.agent))
    state = Ledger(spec.path).state()
    print(
        json.dumps(
            {
                "agent": spec.name,
                "goal": spec.goal.strip(),
                "status": state.status,
                "parent": state.parent,
                "evals_locked": state.evals_sha256,
                "budget": asdict(Budget.for_spec(spec.budget)),
                "trials": state.trial_count,
                "latest_eval": state.latest_eval,
            },
            indent=2,
        )
    )
    return EXIT_OK


COMMANDS = {
    "list": cmd_list,
    "lock-evals": cmd_lock_evals,
    "eval": cmd_eval,
    "clone": cmd_clone,
    "promote": cmd_promote,
    "status": cmd_status,
}


def build_parser() -> argparse.ArgumentParser:
    """Argument parser for all subcommands."""
    parser = argparse.ArgumentParser(prog="lab", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="lab root (default: cwd)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="list agents, status, and trial counts")
    p = sub.add_parser("lock-evals", help="lock the eval suite (evaluator only)")
    p.add_argument("agent")
    p.add_argument("--note", help="why the suite was (re)locked")
    p = sub.add_parser("eval", help="run an agent's eval suite")
    p.add_argument("agent")
    p = sub.add_parser("clone", help="copy an agent under a new name")
    p.add_argument("source")
    p.add_argument("name")
    p.add_argument("--goal", help="replace the goal in the clone's spec")
    p = sub.add_parser("promote", help="promote a candidate after review")
    p.add_argument("agent")
    p.add_argument("--note", required=True, help="reviewer's note (required)")
    p = sub.add_parser("status", help="show status, budget, and latest eval")
    p.add_argument("agent")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return an exit code."""
    args = build_parser().parse_args(argv)
    try:
        return COMMANDS[args.command](args.root.resolve(), args)
    except LabError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_ERROR


def run() -> None:
    """Console-script entry point."""
    sys.exit(main())
