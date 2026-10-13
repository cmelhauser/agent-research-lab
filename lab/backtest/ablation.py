"""Ablation: removing a layer from a strategy must make it worse.

A strategy module may define `ablations()` returning {layer name: strategy
function with that one layer removed}. A layer only earns its place if the
variant without it scores a lower Sharpe than the full strategy.
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.backtest.acceptance import load_module, period_of
from lab.backtest.engine import Costs, Strategy
from lab.backtest.metrics import sharpe


class Ablation(NamedTuple):
    """One removed layer and what it did to the Sharpe ratio."""

    layer: str
    sharpe_without: float
    sharpe_full: float

    @property
    def helps(self) -> bool:
        """True if removing the layer made the strategy worse."""
        return self.sharpe_without < self.sharpe_full


def load_ablations(agent_dir: Path) -> dict[str, Strategy]:
    """The agent's ablated variants, or an empty dict if it defines none."""
    module = load_module(agent_dir)
    if not hasattr(module, "ablations"):
        return {}
    return dict(module.ablations())


def run_ablations(
    agent_dir: Path, strategy: Strategy, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp
) -> list[Ablation]:
    """Per-period Sharpe of the full strategy and of each variant over bars from `start`."""
    full = sharpe(period_of(strategy, bars, costs, start).returns)
    return [
        Ablation(layer, sharpe(period_of(variant, bars, costs, start).returns), full)
        for layer, variant in load_ablations(agent_dir).items()
    ]
