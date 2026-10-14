"""Compare components and the ensemble on development bars.

Run from the repo root: .venv/bin/python agents/ict-bot-v3/dev/probe_ensemble.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

# pylint: disable=wrong-import-position
import component_liquidity as liq
import component_regime as reg
import strategy

from lab.research.dev import dev_bars, dev_report


def main() -> None:
    """Print each stream's report, correlations and volatility."""
    bars = dev_bars()
    comps = {
        "trend": strategy.trend_positions(bars),
        "regime": reg.positions(bars),
        "liq": liq.positions(bars),
    }
    ret = bars["close"].pct_change().fillna(0.0)
    for name, pos in comps.items():
        print(name, dev_report(lambda _b, pos=pos: pos), "meanabs", round(float(pos.abs().mean()), 4))
    print("ensemble", dev_report(strategy.positions))
    streams = [(p.shift(1).fillna(0.0) * ret).to_numpy() for p in comps.values()]
    print(np.corrcoef(streams).round(2))
    print([float(np.std(s)) for s in streams])


if __name__ == "__main__":
    main()
