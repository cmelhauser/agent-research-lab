"""Sanity-check `tools/strategy.py` on development bars.

Run from the repo root:

    .venv/bin/python agents/swarm-complement/dev/check_strategy.py

Prints the development backtest report and confirms the positions do not depend on bars that have not
happened yet and stay in [0, 1].
"""

import importlib.util
from pathlib import Path

from lab.backtest.engine import assert_causal
from lab.research.dev import dev_bars, dev_report

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "strategy.py"


def load_module():
    """Import the sibling `tools/strategy.py` module."""
    spec = importlib.util.spec_from_file_location("swarm_complement_strategy", TOOLS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    """Report, causality check and range check."""
    positions = load_module().positions
    bars = dev_bars()
    assert_causal(positions, bars)
    values = positions(bars)
    assert values.min() >= 0.0, "positions must lie in [0, 1]"
    assert values.max() <= 1.0, "positions must lie in [0, 1]"
    print(dev_report(positions))


if __name__ == "__main__":
    main()
