"""`lab paper ...`: run and report the simulated trading account."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import pandas as pd

from lab.backtest.engine import Costs
from lab.data.cli import make_client, now, store_for
from lab.errors import DataError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.paper import challenge, dollar, etf, report, runner, shadow, sol, swarm
from lab.research.strc import STRC_DATASET, watch_text

EXIT_WAITING = EXIT_NOT_PASSED  # the run could not decide (a data error); benign waits exit 0


def run_incumbent(root: Path, args: argparse.Namespace) -> int:
    """Make the incumbent's decision if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = runner.run_once(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    fill = result.fill
    trade = f"{fill.side} {fill.qty:.6f} BTC at {fill.price:,.2f}" if fill else "no trade"
    print(
        f"paper: decided target exposure {result.target:.3f} at {result.price:,.2f}; "
        f"{trade}; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_shadow(root: Path, args: argparse.Namespace) -> int:
    """Make the shadow account's decision for both assets if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = shadow.run_shadow(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper shadow: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper shadow: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    targets = ", ".join(f"{p} {t:.3f}" for p, t in result.targets.items())
    print(
        f"paper shadow: decided target exposures {targets}; "
        f"{len(result.fills)} trades; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_dollar(root: Path, args: argparse.Namespace) -> int:
    """Make the dollar-weak account's decision for both coins if it hasn't been made yet."""
    store = store_for(root, args)
    key = os.environ.get("FRED_API_KEY", "")
    try:
        settings = dollar.Settings((args.fee_bps, args.slippage_bps), key)
        result = dollar.run_dollar(root, store, make_client(), now(), settings)
    except DataError as e:
        print(f"paper dollar: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper dollar: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    targets = ", ".join(f"{p} {t:.3f}" for p, t in result.targets.items())
    print(
        f"paper dollar: decided target exposures {targets}; "
        f"{len(result.fills)} trades; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def run_etf(root: Path, args: argparse.Namespace) -> int:
    """Make the diversifier ETF account's decision if there is a new trading day to act on."""
    store = store_for(root, args)
    try:
        result = etf.run_etf(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper etf: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper etf: {result.status}")
        return EXIT_OK  # a benign wait: already decided, no new trading day, or stale prices
    held = ", ".join(f"{t} {w:.0%}" for t, w in sorted(result.targets.items()))
    print(f"paper etf: decided holdings {held}; equity {result.equity:,.2f}")
    return EXIT_OK


def run_sol(root: Path, args: argparse.Namespace) -> int:
    """Make the SOL observation account's decision if it hasn't been made yet."""
    store = store_for(root, args)
    try:
        result = sol.run_sol(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper sol: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper sol: {result.status}")
        return EXIT_OK  # a benign wait: already decided, or the day's bar is not closed yet
    exposure, price = f"{result.target:.3f}", f"{result.price:,.2f}"
    print(f"paper sol: decided target exposure {exposure} at {price}; equity {result.equity:,.2f}")
    return EXIT_OK


def run_swarm(root: Path, args: argparse.Namespace) -> int:
    """Combine the members' latest decisions into the swarm's book, then run the intraday guard."""
    status, row = swarm.run_swarm(root)
    if row is None:
        print(f"paper swarm: {status}")
    else:
        book = ", ".join(f"{k} {v:.3f}" for k, v in sorted(row["book"].items()))
        print(f"paper swarm: scale {row['scale']:.2f}, book {book}; equity {row['equity']:,.2f}")
    try:
        print(f"paper swarm: {swarm.guard_check(root, store_for(root, args), make_client(), now())}")
    except DataError as e:
        print(f"paper swarm guard: {e}")
        return EXIT_WAITING
    return EXIT_OK


def cmd_run(root: Path, args: argparse.Namespace) -> int:
    """Make today's decision if it hasn't been made yet (safe to run every hour)."""
    codes = []
    if args.account in {"incumbent", "all"}:
        codes.append(run_incumbent(root, args))
    if args.account in {"shadow", "all"}:
        codes.append(run_shadow(root, args))
    if args.account in {"dollar", "all"}:
        codes.append(run_dollar(root, args))
    if args.account in {"etf", "all"}:
        codes.append(run_etf(root, args))
    if args.account in {"sol", "all"}:
        codes.append(run_sol(root, args))
    if args.account in {"swarm", "all"}:
        codes.append(run_swarm(root, args))  # last, so it sees the members' newest rows
    return max(codes)


def cmd_report(root: Path, args: argparse.Namespace) -> int:
    """Print how the paper account(s) are doing and whether they track the backtest."""
    store, costs = store_for(root, args), Costs(args.fee_bps, args.slippage_bps)
    if args.account in {"incumbent", "all"}:
        print(report.drift_report(root, store, costs))
    if args.account in {"shadow", "all"}:
        print(shadow.shadow_report(root, store, costs))
    if args.account in {"dollar", "all"}:
        print(dollar.dollar_report(root, store, costs))
    if args.account in {"etf", "all"}:
        print(etf.etf_report(root, store, costs))
    if args.account in {"sol", "all"}:
        print(sol.sol_report(root, store, costs))
    if args.account in {"swarm", "all"}:
        print(swarm.swarm_report(root))
    return EXIT_OK


def cmd_challenge(root: Path, args: argparse.Namespace) -> int:
    """Print the mock-evaluation view: each account's logged equity through the decision sub-family."""
    chosen = list(challenge.ACCOUNTS) if args.account == "all" else [args.account]
    print(challenge.challenge_report(root, chosen))
    return EXIT_OK


def cmd_watch(root: Path, args: argparse.Namespace) -> int:
    """Print a watch-only note on STRC from stored prices (fetch them with `lab data yahoo-daily`)."""
    try:
        frame = store_for(root, args).read(STRC_DATASET)
    except DataError:
        print("STRC watch: no stored prices yet (run `lab data yahoo-daily STRC`).")
        return EXIT_OK
    print(watch_text(frame, pd.Timestamp(now())))
    return EXIT_OK


def register(sub: argparse._SubParsersAction) -> None:
    """Add `lab paper ...` to the main parser."""
    paper = sub.add_parser(
        "paper",
        help="paper trading: four simulated accounts (incumbent, shadow, dollar-weak, ETFs) and their swarm",
    )
    paper.add_argument("--data-dir", help="store location (default: $LAB_DATA_DIR or <root>/data)")
    cmds = paper.add_subparsers(dest="action", required=True)
    for name, func, help_text in (
        ("run", cmd_run, "make today's decision if it has not been made yet"),
        ("report", cmd_report, "equity, position, trades and tracking against the backtest"),
        ("watch", cmd_watch, "a watch-only note on STRC (no position held)"),
        (
            "challenge",
            cmd_challenge,
            "mock evaluations: the accounts' logged equity under the prop rule shapes",
        ),
    ):
        p = cmds.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument(
            "--account",
            choices=("incumbent", "shadow", "dollar", "etf", "sol", "swarm", "all"),
            default="incumbent",
            help="which account(s)",
        )
        p.add_argument("--fee-bps", type=float, default=5.0)
        p.add_argument("--slippage-bps", type=float, default=5.0)
