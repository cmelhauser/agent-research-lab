"""Score a trading agent's strategy on the validation period.

`agents/<name>/evals/run.py` is a thin, hash-locked wrapper around `evaluate`.
The strategy is `agents/<name>/tools/strategy.py::positions(bars)`: target
positions in [-1, 1] per bar, decided with only what was known at each bar's
close. Metrics are computed on validation bars only; the strategy also sees the
development bars before them, as history.

Every call is a trial. The Deflated Sharpe counts the research that led here
(`BASE_TRIALS`) plus every earlier scorecard in the agent's `runs/` folder.
"""

from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, Strategy, assert_causal, backtest, fold_win_share
from lab.backtest.metrics import (
    annualized_sharpe,
    deflated_sharpe,
    max_drawdown,
    probabilistic_sharpe,
    sharpe,
)
from lab.data.store import EVENT_TIME, Store
from lab.errors import DataError, LookAheadError
from lab.research import dev
from lab.research.split import VALIDATION_START

BASE_TRIALS = 162  # 135 timeframe-scan tests + 27 baseline variants (docs/research/results)
FOLDS = 4
TOOL = Path("tools") / "strategy.py"
# Reading market data or the network from inside a strategy would bypass the causal check.
FORBIDDEN = re.compile(r"read_parquet|\bStore\b|\bdata/|holdout|\bopen\(|\brequests\b|urllib|socket|dev_bars")


def audit_source(agent_dir: Path) -> None:
    """Raise if any strategy file reads data or the network itself."""
    for path in sorted((agent_dir / "tools").rglob("*.py")):
        match = FORBIDDEN.search(path.read_text(encoding="utf-8"))
        if match:
            raise LookAheadError(f"{path.name}: strategies get bars as an argument, found {match.group()!r}")


def load_strategy(agent_dir: Path) -> Strategy:
    """Import `positions` from the agent's tools/strategy.py."""
    path = agent_dir / TOOL
    if not path.exists():
        raise DataError(f"{path} does not exist")
    spec = importlib.util.spec_from_file_location("agent_strategy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not callable(getattr(module, "positions", None)):
        raise DataError(f"{path} must define positions(bars) -> Series")
    return module.positions


def prior_sharpes(agent_dir: Path) -> list[float]:
    """Per-period validation Sharpe ratios from this agent's earlier scorecards."""
    found = []
    for card in sorted((agent_dir / "runs").glob("*-eval.json")):
        metrics = json.loads(card.read_text(encoding="utf-8")).get("metrics", {})
        if "sharpe_period" in metrics:
            found.append(float(metrics["sharpe_period"]))
    return found


def trial_variance(history: list[float], current: float, observations: int) -> float:
    """Variance of Sharpe ratios across trials, never below the null sampling variance 1/T.

    Trials of one agent are highly correlated, so their spread understates how
    much luck a search can produce; the floor keeps the deflation honest.
    """
    floor = 1.0 / max(observations, 1)
    sample = [*history, current]
    return max(float(np.var(sample, ddof=1)), floor) if len(sample) >= 3 else floor


class Validation(NamedTuple):
    """The strategy's validation-period results, and what they are judged against."""

    returns: pd.Series
    benchmark: pd.Series
    trades: int
    exposure: float
    per_year: float


def run_validation(strategy: Strategy, bars: pd.DataFrame, costs: Costs) -> Validation:
    """Backtest the strategy over all bars and keep the validation slice."""
    assert_causal(strategy, bars)
    position = strategy(bars)
    result = backtest(bars, position, costs)
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    start = (bars[EVENT_TIME] >= VALIDATION_START).to_numpy()
    changes = position.shift(1).fillna(0.0).diff().abs() > 0
    return Validation(
        result.returns[start],
        held.returns[start],
        int(changes[start].sum()),
        result.exposure,
        pd.Timedelta(days=365) / bars[EVENT_TIME].diff().median(),
    )


def evaluate(agent_dir: Path, store: Store | None = None, costs: Costs | None = None) -> dict[str, float]:
    """Validation-period metrics for the agent's strategy."""
    audit_source(agent_dir)
    bars = dev.training_bars("4h", store)
    v = run_validation(load_strategy(agent_dir), bars, costs or Costs())
    period_sharpe = sharpe(v.returns)
    history = prior_sharpes(agent_dir)
    variance = trial_variance(history, period_sharpe, len(v.returns))
    return {
        "dsr": deflated_sharpe(v.returns, BASE_TRIALS + len(history) + 1, variance),
        "psr": probabilistic_sharpe(v.returns),
        "sharpe_annual": annualized_sharpe(v.returns, v.per_year),
        "sharpe_period": period_sharpe,
        "max_drawdown": max_drawdown(v.returns),
        "trades": float(v.trades),
        "fold_win_share": fold_win_share(v.returns, v.benchmark, FOLDS),
        "exposure": v.exposure,
        "observations": float(len(v.returns)),
    }
