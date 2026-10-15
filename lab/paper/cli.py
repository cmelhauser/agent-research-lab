"""`lab paper ...`: run and report the simulated trading account."""

from __future__ import annotations

import argparse
from pathlib import Path

from lab.backtest.engine import Costs
from lab.data.cli import make_client, now, store_for
from lab.errors import DataError
from lab.paper import report, runner

EXIT_OK, EXIT_WAITING = 0, 1


def cmd_run(root: Path, args: argparse.Namespace) -> int:
    """Make today's decision if it hasn't been made yet (safe to run every hour)."""
    store = store_for(root, args)
    try:
        result = runner.run_once(root, store, make_client(), now(), (args.fee_bps, args.slippage_bps))
    except DataError as e:
        print(f"paper: {e}")
        return EXIT_WAITING
    if result.status != "decided":
        print(f"paper: {result.status}")
        return EXIT_OK if result.status.startswith("already") else EXIT_WAITING
    fill = result.fill
    trade = f"{fill.side} {fill.qty:.6f} BTC at {fill.price:,.2f}" if fill else "no trade"
    print(
        f"paper: decided target exposure {result.target:.3f} at {result.price:,.2f}; "
        f"{trade}; equity {result.equity:,.2f}"
    )
    return EXIT_OK


def cmd_report(root: Path, args: argparse.Namespace) -> int:
    """Print how the paper account is doing and whether it tracks the backtest."""
    print(report.drift_report(root, store_for(root, args), Costs(args.fee_bps, args.slippage_bps)))
    return EXIT_OK


def register(sub: argparse._SubParsersAction) -> None:
    """Add `lab paper ...` to the main parser."""
    paper = sub.add_parser("paper", help="paper trading: a simulated account following sma100+voltarget")
    paper.add_argument("--data-dir", help="store location (default: $LAB_DATA_DIR or <root>/data)")
    cmds = paper.add_subparsers(dest="action", required=True)
    for name, func, help_text in (
        ("run", cmd_run, "make today's decision if it has not been made yet"),
        ("report", cmd_report, "equity, position, trades and tracking against the backtest"),
    ):
        p = cmds.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument("--fee-bps", type=float, default=5.0)
        p.add_argument("--slippage-bps", type=float, default=5.0)
