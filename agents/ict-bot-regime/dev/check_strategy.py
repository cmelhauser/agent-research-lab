"""Sanity-check `tools/strategy.py` on development bars.

Run from the repo root:

    .venv/bin/python agents/ict-crypto-bot/dev/check_strategy.py

Prints the backtest report (Sharpe, drawdown, trades, fold win share,
exposure) and confirms the strategy's positions don't depend on bars
that haven't happened yet.
"""

import importlib.util
from pathlib import Path

from lab.backtest.engine import assert_causal
from lab.research.dev import dev_bars, dev_report

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "strategy.py"


def load_positions():
    """Import `positions` from the sibling `tools/strategy.py`."""
    spec = importlib.util.spec_from_file_location("ict_strategy", TOOLS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.positions


def main() -> None:
    """Report backtest stats and confirm causality on development bars."""
    positions = load_positions()
    bars = dev_bars()
    assert_causal(positions, bars)
    print("causal: ok")
    print(dev_report(positions))


if __name__ == "__main__":
    main()
