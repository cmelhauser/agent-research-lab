"""Sanity-check `tools/strategy.py` on development bars.

Run from the repo root:

    .venv/bin/python agents/ict-bot-liquidity/dev/check_strategy.py

Prints the backtest report (Sharpe, drawdown, trades, fold win share,
exposure) for the full strategy and for every entry in `ablations()`,
confirms the full strategy's positions don't depend on bars that haven't
happened yet, and checks that every ablation's development Sharpe is lower
than the full strategy's -- a free, uncounted proxy for the goal's actual
requirement, which is judged on the validation Sharpe the eval suite scores.
"""

import importlib.util
import sys
from pathlib import Path

from lab.backtest.engine import assert_causal
from lab.research.dev import dev_bars, dev_report

TOOLS = Path(__file__).resolve().parents[1] / "tools" / "strategy.py"


def load_module():
    """Import the sibling `tools/strategy.py` module."""
    spec = importlib.util.spec_from_file_location("ict_strategy", TOOLS)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses needs the module registered to resolve types
    spec.loader.exec_module(module)
    return module


def main() -> None:
    """Report backtest stats and confirm causality on development bars."""
    module = load_module()
    bars = dev_bars()
    assert_causal(module.positions, bars)
    print("causal: ok")
    full_report = dev_report(module.positions)
    print("full:", full_report)
    full_sharpe = full_report["sharpe_annual"]
    for name, strategy in module.ablations().items():
        report = dev_report(strategy)
        lower = report["sharpe_annual"] < full_sharpe
        print(f"{name}: {report} (lower than full: {lower})")


if __name__ == "__main__":
    main()
