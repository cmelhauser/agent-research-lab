"""Report dev Sharpe for the strategy with module constants overridden.

Usage: .venv/bin/python agents/ict-bot-v2/dev/probe_params.py TARGET_VOL=0.006 REBALANCE_BAND=0.1
"""

import sys

from check_strategy import load_module

from lab.research.dev import dev_report


def main() -> None:
    """Apply NAME=value overrides, then print the full report and each ablation."""
    module = load_module()
    for arg in sys.argv[1:]:
        name, value = arg.split("=")
        setattr(module, name, float(value))
    print("full", dev_report(module.positions))
    for name, fn in module.ablations().items():
        print(name, round(dev_report(fn)["sharpe_annual"], 3))


if __name__ == "__main__":
    main()
