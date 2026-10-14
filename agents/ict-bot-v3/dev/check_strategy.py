"""Sanity-check `tools/strategy.py` on development bars.

Run from the repo root:

    .venv/bin/python agents/ict-bot-tuned/dev/check_strategy.py

Prints the backtest report (Sharpe, drawdown, trades, fold win share,
exposure) for the full strategy and for each ablation, confirms the
strategy's positions don't depend on bars that haven't happened yet, and
checks that every ablation scores a lower development Sharpe than the
full strategy (a development-data proxy for the goal's validation-Sharpe
requirement, since builders can't read validation data directly).
"""

import importlib.util
import sys
from pathlib import Path

from lab.backtest.engine import assert_causal
from lab.research.dev import dev_bars, dev_report

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "strategy.py"


def load_module():
    """Import the sibling `tools/strategy.py` module."""
    sys.path.insert(0, str(TOOLS.parent))
    spec = importlib.util.spec_from_file_location("ict_strategy", TOOLS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    """Report backtest stats and confirm causality on development bars."""
    module = load_module()
    bars = dev_bars()
    assert_causal(module.positions, bars)
    print("causal: ok")
    full_report = dev_report(module.positions)
    print("full", full_report)
    full_sharpe = full_report["sharpe_annual"]
    for name, variant in module.ablations().items():
        report = dev_report(variant)
        verdict = "ok" if report["sharpe_annual"] < full_sharpe else "WORSE THAN FULL -- investigate"
        print(name, report, verdict)


if __name__ == "__main__":
    main()
