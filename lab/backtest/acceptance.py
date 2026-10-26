"""Score a trading agent's strategy on the validation period.

`agents/<name>/evals/run.py` is a thin, hash-locked wrapper around `evaluate`.
The strategy is `agents/<name>/tools/strategy.py::positions(bars)`: target
positions in [-1, 1] per bar, decided with only what was known at each bar's
close. Metrics are computed on validation bars only; the strategy also sees the
development bars before them, as history.

Every call is a trial. The Deflated Sharpe counts the research that led here
(`BASE_TRIALS`) plus every earlier evaluation of the agent's whole family (itself,
its parent and its clones).
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import MATERIAL_TRADE, Costs, Strategy, assert_causal, backtest, fold_win_share
from lab.backtest.lineage import collect_family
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
from lab.research.thresholds import alpha_t_stats

BASE_TRIALS = 162  # 135 timeframe-scan tests + 27 baseline variants (docs/research/results)
FOLDS = 4
TOOL = Path("tools") / "strategy.py"
# Reading market data or the network from inside a strategy would bypass the causal check.
FORBIDDEN = re.compile(
    r"read_parquet|read_feather|read_csv|read_table|read_bytes|read_text|np\.load|pickle|\bStore\b|\bdata/|holdout"
    r"|\bopen\(|\brequests\b|urllib|socket|dev_bars|training_bars|load_bars|lab\.research\.(?:dev|split|timeframe|leads)|lab\.data"
    r"|importlib|__import__|subprocess|\bos\b|pathlib|\bPath\b"
)
DATA_FILES = {".csv", ".parquet", ".feather", ".pkl", ".pickle", ".npy", ".npz", ".h5", ".db", ".sqlite"}


def audit_source(agent_dir: Path) -> None:
    """Raise if any strategy file reads data or the network itself."""
    for path in sorted((agent_dir / "tools").rglob("*")):
        if path.suffix in DATA_FILES:
            raise LookAheadError(f"{path.name}: a data file in tools/ could hold future prices")
        match = FORBIDDEN.search(path.read_text(encoding="utf-8")) if path.suffix == ".py" else None
        if match:
            raise LookAheadError(f"{path.name}: strategies get bars as an argument, found {match.group()!r}")


def load_module(agent_dir: Path):
    """Import the agent's tools/strategy.py.

    The tools folder is on the import path while the module loads, so a strategy may import
    sibling modules there (for example component strategies it combines). Those siblings are
    forgotten afterwards, so another version of the same agent loaded later gets its own.
    """
    path = agent_dir / TOOL
    if not path.exists():
        raise DataError(f"{path} does not exist")
    name = f"agent_strategy_{agent_dir.name}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    # Registered before running, as the import system does: dataclasses and typing look the
    # module up by name, so `from __future__ import annotations` plus @dataclass fails without it.
    sys.modules[name] = module
    known = set(sys.modules)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
        for added in set(sys.modules) - known:
            sys.modules.pop(added, None)
    return module


def load_strategy(agent_dir: Path) -> Strategy:
    """The agent's `positions` function."""
    module = load_module(agent_dir)
    if not callable(getattr(module, "positions", None)):
        raise DataError(f"{agent_dir / TOOL} must define positions(bars) -> Series")
    return module.positions


def prior_sharpes(agent_dir: Path) -> list[float]:
    """Per-period validation Sharpe ratios from this agent's earlier scorecards."""
    found = []
    for card in sorted((agent_dir / "runs").glob("*-eval.json")):
        metrics = json.loads(card.read_text(encoding="utf-8")).get("metrics", {})
        if "sharpe_period" in metrics:
            found.append(float(metrics["sharpe_period"]))
    return found


def prior_evaluations(agent_dir: Path, history: list[float]) -> int:
    """Evaluations already spent by the agent's whole family (parent and clones), at least its own."""
    root = agent_dir.parent.parent
    family = collect_family(root, agent_dir.name).evaluations if (root / "agents").is_dir() else 0
    return max(family, len(history))


def trial_variance(history: list[float], current: float, observations: int) -> float:
    """Variance of Sharpe ratios across trials, never below the null sampling variance 1/T.

    Trials of one agent are highly correlated, so their spread understates how
    much luck a search can produce; the floor keeps the deflation honest.
    """
    floor = 1.0 / max(observations, 1)
    sample = [*history, current]
    return max(float(np.var(sample, ddof=1)), floor) if len(sample) >= 3 else floor


class Period(NamedTuple):
    """A strategy's results over one period, and what they are judged against."""

    returns: pd.Series
    benchmark: pd.Series
    trades: int
    exposure: float
    per_year: float


def run_period(strategy: Strategy, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp) -> Period:
    """Backtest over all bars (so the strategy has its history) and keep bars from `start` on."""
    assert_causal(strategy, bars)
    return period_of(strategy, bars, costs, start)


def period_of(strategy: Strategy, bars: pd.DataFrame, costs: Costs, start: pd.Timestamp) -> Period:
    """Like `run_period` without the (slow) causality re-runs."""
    position = strategy(bars)
    result = backtest(bars, position, costs)
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    inside = bars[EVENT_TIME] >= start
    mask = inside.to_numpy()
    changes = position.shift(1).fillna(0.0).diff().abs() > MATERIAL_TRADE  # resizing is not a trade
    return Period(
        result.returns[mask],
        held.returns[mask],
        int(changes[inside].sum()),
        result.exposure,
        pd.Timedelta(days=365) / bars[EVENT_TIME].diff().median(),
    )


def alpha_t(period: Period) -> float:
    """t-statistic of the strategy's alpha against buy and hold (beta-neutral evidence of skill)."""
    if len(period.returns) < 3:
        return 0.0
    with np.errstate(all="ignore"):
        value = float(alpha_t_stats(period.returns.to_numpy()[None, :], period.benchmark.to_numpy())[0])
    return value if math.isfinite(value) else 0.0


def score(period: Period, n_trials: int, variance: float) -> dict[str, float]:
    """Every metric the specs ask about, deflated for `n_trials` trials."""
    r = period.returns
    return {
        "alpha_t": alpha_t(period),
        "dsr": deflated_sharpe(r, n_trials, variance),
        "psr": probabilistic_sharpe(r),
        "sharpe_annual": annualized_sharpe(r, period.per_year),
        "sharpe_period": sharpe(r),
        "max_drawdown": max_drawdown(r),
        "trades": float(period.trades),
        "fold_win_share": fold_win_share(r, period.benchmark, FOLDS),
        "exposure": period.exposure,
        "observations": float(len(r)),
    }


def evaluate(agent_dir: Path, store: Store | None = None, costs: Costs | None = None) -> dict[str, float]:
    """Validation-period metrics for the agent's strategy."""
    audit_source(agent_dir)
    bars = dev.training_bars("4h", store)
    period = run_period(load_strategy(agent_dir), bars, costs or Costs(), VALIDATION_START)
    history = prior_sharpes(agent_dir)
    variance = trial_variance(history, sharpe(period.returns), len(period.returns))
    return score(period, BASE_TRIALS + prior_evaluations(agent_dir, history) + 1, variance)
