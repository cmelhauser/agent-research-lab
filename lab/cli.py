"""`lab` command line.

Exit codes: 0 success (for `eval`: criteria passed), 1 eval ran but did not
pass, 2 error.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import traceback
import uuid
from dataclasses import asdict
from pathlib import Path

import yaml

from lab.backtest.cli import register as register_backtest
from lab.budget import Budget
from lab.data.cli import register as register_data
from lab.errors import LabError
from lab.evals import git_sha, run_eval, write_scorecard
from lab.exit_codes import EXIT_ERROR, EXIT_NOT_PASSED, EXIT_OK  # re-exported for callers
from lab.integrity import hash_evals
from lab.ledger import LEDGER, Ledger
from lab.paper.cli import register as register_paper
from lab.promotion import reviewed_candidate
from lab.research.cli import register as register_research
from lab.spec import load_spec
from lab.training import diff_violations, train_status


def _agent_dir(root: Path, name: str) -> Path:
    """The folder of agent `name` under `root`."""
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
    latest = reviewed_candidate(spec.name, ledger.state(), spec.path)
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
                "latest_review": state.reviews[-1] if state.reviews else None,
                "training_run": state.train_run,
            },
            indent=2,
        )
    )
    return EXIT_OK


def cmd_review(root: Path, args: argparse.Namespace) -> int:
    """Record the red-team verdict on the latest eval."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    state = ledger.state()
    if state.latest_eval is None:
        raise LabError(f"{spec.name}: nothing to review; run `lab eval` first")
    ledger.append("review", verdict=args.verdict, note=args.note, after_trial=state.latest_eval["trial"])
    print(f"{spec.name}: review recorded ({args.verdict}) for trial {state.latest_eval['trial']}")
    return EXIT_OK


def cmd_retire(root: Path, args: argparse.Namespace) -> int:
    """Retire an agent (the user's decision): a final status, recorded in the ledger with the reason."""
    spec = load_spec(_agent_dir(root, args.agent))
    Ledger(spec.path).set_status("retired", args.note)
    print(f"{spec.name}: retired")
    return EXIT_OK


def cmd_check_diff(root: Path, args: argparse.Namespace) -> int:
    """Fail if uncommitted changes go beyond what a builder may touch."""
    spec = load_spec(_agent_dir(root, args.agent))
    violations = diff_violations(root, spec.name)
    for path in violations:
        print(f"not allowed for builder of {spec.name}: {path}")
    if violations:
        return EXIT_NOT_PASSED
    print(f"{spec.name}: changes are within the builder's paths")
    return EXIT_OK


def cmd_train_start(root: Path, args: argparse.Namespace) -> int:
    """Open a training run on committed code under a locked eval suite."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    ledger.ensure_registered()
    state = ledger.state()
    if state.train_run is not None:
        raise LabError(
            f"{spec.name}: run {state.train_run['run_id']} is still open; `lab train stop` it first"
        )
    if state.evals_sha256 is None:
        raise LabError(f"{spec.name}: lock the eval suite before training (`lab lock-evals`)")
    sha = git_sha(spec.path)
    if sha is None or sha.endswith("-dirty"):
        raise LabError(f"{spec.name}: commit the agent before training (git state: {sha})")
    ledger.set_status("training", "training run started")
    budget = asdict(Budget.for_spec(spec.budget))
    started = ledger.append("train_started", run_id=uuid.uuid4().hex[:8], base_sha=sha, budget=budget)
    print(json.dumps({"run_id": started["run_id"], "base_sha": sha, "budget": budget}, indent=2))
    return EXIT_OK


def cmd_train_status(root: Path, args: argparse.Namespace) -> int:
    """Print progress of the open training run and whether to stop."""
    spec = load_spec(_agent_dir(root, args.agent))
    print(json.dumps(train_status(spec, Ledger(spec.path).state()), indent=2))
    return EXIT_OK


def cmd_train_stop(root: Path, args: argparse.Namespace) -> int:
    """Close the open training run, recording why it stopped."""
    spec = load_spec(_agent_dir(root, args.agent))
    ledger = Ledger(spec.path)
    status = train_status(spec, ledger.state())
    ledger.append("train_finished", run_id=status["run_id"], reason=args.reason, rounds=status["rounds"])
    print(f"{spec.name}: run {status['run_id']} finished after {status['rounds']} rounds ({args.reason})")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    """Argument parser for all subcommands."""
    parser = argparse.ArgumentParser(prog="lab", description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="lab root (default: cwd)")
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name, func, help_text, *args):
        """Register one sub-command with its handler, help text and extra arguments."""
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        for arg in args:
            p.add_argument(arg)
        return p

    command("list", cmd_list, "list agents, status, and trial counts")
    command("lock-evals", cmd_lock_evals, "lock the eval suite (evaluator only)", "agent").add_argument(
        "--note", help="why the suite was (re)locked"
    )
    command("eval", cmd_eval, "run an agent's eval suite", "agent")
    command("clone", cmd_clone, "copy an agent under a new name", "source", "name").add_argument(
        "--goal", help="replace the goal in the clone's spec"
    )
    command("promote", cmd_promote, "promote a reviewed candidate", "agent").add_argument(
        "--note", required=True, help="reviewer's note (required)"
    )
    command("status", cmd_status, "show status, budget, latest eval and review", "agent")
    command("retire", cmd_retire, "retire an agent (final; the user's decision)", "agent").add_argument(
        "--note", required=True, help="why it is retired"
    )
    p = command("review", cmd_review, "record a red-team verdict on the latest eval", "agent")
    p.add_argument("--verdict", required=True, choices=["pass", "fail"])
    p.add_argument("--note", required=True, help="the red-team's findings")
    command("check-diff", cmd_check_diff, "verify uncommitted changes stay in builder paths", "agent")

    train = sub.add_parser("train", help="manage a training run").add_subparsers(dest="action", required=True)
    for name, func, help_text in (
        ("start", cmd_train_start, "open a training run"),
        ("status", cmd_train_status, "progress and stop decision (JSON)"),
        ("stop", cmd_train_stop, "close the training run"),
    ):
        p = train.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument("agent")
    p.add_argument("--reason", required=True, help="why training stopped")
    register_data(sub)
    register_research(sub)
    register_backtest(sub)
    register_paper(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return an exit code."""
    args = build_parser().parse_args(argv)
    try:
        return args.func(args.root.resolve(), args)
    except LabError as e:
        print(f"error: {e}", file=sys.stderr)
        return EXIT_ERROR
    except Exception as e:  # pylint: disable=broad-exception-caught
        # An unexpected crash is an error (2), never 1: callers treat 1 as an ordinary "did not pass".
        traceback.print_exc()
        print(f"error: unexpected {type(e).__name__}: {e}", file=sys.stderr)
        return EXIT_ERROR


def run() -> None:
    """Console-script entry point."""
    sys.exit(main())
