"""Score a trading agent by what it adds to the swarm, not by what it earns alone.

`agents/<name>/evals/run.py` is a thin, hash-locked wrapper around `evaluate`. The strategy is
`agents/<name>/tools/strategy.py::positions(bars)` on BTC 4-hour bars, long or flat (negative targets are
clipped to zero), decided at each bar's close. The agent's daily returns, scaled to the reference's
volatility, are mixed at a fixed 10% weight into two reference portfolios on the validation days
(2023-2024): the swarm's trailing-performance gate (computed on the existing pool, so adding the agent
cannot reshuffle its clusters) and the equal mix of every agent.
Development bars are everything before 2023; the pool's own holdout (2025+) is never read.

Why a fixed-weight mix: an earlier version re-ran the gate with the agent added to the pool. Adding any
column, even a zero-return one, changed the gate's clusters and moved its validation Sharpe by -0.10 to
+0.42, which is ten times larger than any score the agent could earn, so that score measured the gate's
sensitivity, not the agent. The fixed-weight mix is deterministic, and a placebo floor guards the rest:

complement_score = mean change in Sharpe + 0.5 x mean change in maximum drawdown (positive: smaller)
                   - 0.5 x (largest correlation with an existing agent - 0.6, if positive)
                   - the 95th percentile of the same change for 20 zero-mean noise agents of equal volatility
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from lab.backtest.acceptance import audit_source, load_strategy
from lab.backtest.engine import Costs, assert_causal, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research import dev
from lab.research.classical import PER_YEAR
from lab.research.gate import VARIANTS, features_for, net_returns, walk_forward
from lab.research.pool import agent_returns
from lab.research.split import VALIDATION_START
from lab.research.threads import CONTEXTS, contexts_from

COSTS = Costs(5.0, 5.0)  # 10 bps per side, as every research agent
CORR_FREE, CORR_WEIGHT, DRAWDOWN_WEIGHT = 0.6, 0.5, 0.5
DOWNTREND = (CONTEXTS[2], CONTEXTS[3])  # the 60-day trend is down, calm or volatile
MIN_DAYS = 30
MIX, PLACEBOS, PLACEBO_QUANTILE, SEED = 0.10, 20, 0.95, 0
NAME = "candidate"


def daily_returns(bars: pd.DataFrame, position: pd.Series) -> tuple[pd.Series, int]:
    """The strategy's net 4-hour returns compounded into UTC days, and its number of position changes."""
    result = backtest(bars, position, COSTS)
    day = pd.to_datetime(bars[EVENT_TIME], utc=True).dt.normalize().to_numpy()
    daily = (1.0 + pd.Series(result.returns.to_numpy(), index=day)).groupby(level=0).prod() - 1.0
    changes = int((position.shift(1).fillna(0.0).diff().abs() > 0).sum())
    return daily, changes


def finite(value: float) -> float:
    """A metric must be a finite number; an undefined one scores zero."""
    return float(value) if math.isfinite(value) else 0.0


def gate_net(store: Store, frame: pd.DataFrame) -> pd.Series:
    """The trailing-performance gate's net returns on a pool, walk-forward."""
    walk = walk_forward(VARIANTS[0], frame, features_for(store, frame))
    return net_returns(walk.weights, frame)


def standing(store: Store, withheld: pd.DataFrame) -> tuple[float, float]:
    """The candidate's largest correlation with an existing agent, and its Sharpe on the validation days
    when the 60-day trend is down (0 when there are too few)."""
    window = withheld[withheld.index >= VALIDATION_START]
    correlation = float(window.drop(columns=NAME).corrwith(window[NAME]).abs().max())
    context = contexts_from(features_for(store, withheld))
    down = context.index[context.isin(DOWNTREND) & (context.index >= VALIDATION_START)]
    down_sharpe = annualized_sharpe(withheld.loc[down, NAME], PER_YEAR) if len(down) >= MIN_DAYS else 0.0
    return correlation, down_sharpe


def run_candidate(agent_dir: Path, store: Store) -> tuple[pd.Series, int, float]:
    """The agent's daily returns, its number of position changes and its validation-period exposure."""
    audit_source(agent_dir)
    strategy = load_strategy(agent_dir)
    bars = dev.training_bars("4h", store)
    assert_causal(strategy, bars)
    position = strategy(bars).clip(lower=0.0, upper=1.0)
    mine, trades = daily_returns(bars, position)
    return mine, trades, float(position[bars[EVENT_TIME] >= VALIDATION_START].mean())


def mixed_change(base: pd.Series, extra: pd.Series) -> tuple[float, float]:
    """The change in Sharpe and in maximum drawdown (positive: smaller) from mixing `extra` into `base`.

    `extra` is first scaled to the volatility of `base`, so the score does not depend on how much leverage the
    strategy happens to use (an agent can always be sized down or up).
    """
    spread = float(extra.std())
    scaled = extra * (float(base.std()) / spread) if spread > 0 else extra
    mixed = (1.0 - MIX) * base + MIX * scaled
    return (
        annualized_sharpe(mixed, PER_YEAR) - annualized_sharpe(base, PER_YEAR),
        max_drawdown(base) - max_drawdown(mixed),
    )


def mean_change(bases: list[pd.Series], extra: pd.Series) -> tuple[float, float]:
    """The change averaged over the reference portfolios."""
    changes = [mixed_change(base, extra) for base in bases]
    return float(np.mean([c[0] for c in changes])), float(np.mean([c[1] for c in changes]))


def placebo_floor(bases: list[pd.Series], volatility: float) -> float:
    """The 95th percentile of the Sharpe change from mixing in zero-mean noise of the same volatility."""
    rng = np.random.default_rng(SEED)
    index = bases[0].index
    draws = [
        mean_change(bases, pd.Series(rng.normal(0.0, volatility, len(index)), index=index))[0]
        for _ in range(PLACEBOS)
    ]
    return float(np.quantile(draws, PLACEBO_QUANTILE))


def gate_effect(store: Store, mine: pd.Series) -> dict[str, float]:
    """What mixing the agent into the gate and into the equal mix of the pool does on the validation days."""
    pool = agent_returns(store)
    net = gate_net(store, pool)
    days = net.index[net.index >= VALIDATION_START]
    bases = [net[days], pool.mean(axis=1).reindex(days)]
    own = mine.reindex(days).fillna(0.0)
    delta_sharpe, delta_drawdown = mean_change(bases, own)
    correlation, down_sharpe = standing(store, pool.assign(**{NAME: mine.reindex(pool.index).fillna(0.0)}))
    return {
        "delta_sharpe": delta_sharpe,
        "delta_drawdown": delta_drawdown,
        "placebo_floor": placebo_floor(bases, float(own.std())),
        "max_corr": correlation,
        "own_sharpe": annualized_sharpe(own, PER_YEAR),
        "down_trend_sharpe": down_sharpe,
    }


def evaluate(agent_dir: Path, store: Store | None = None) -> dict[str, float]:
    """The complementarity metrics on the validation days."""
    store = store or Store(dev.data_dir())
    mine, trades, exposure = run_candidate(agent_dir, store)
    effect = gate_effect(store, mine)
    penalty = CORR_WEIGHT * max(0.0, effect["max_corr"] - CORR_FREE)
    score = (
        effect["delta_sharpe"]
        + DRAWDOWN_WEIGHT * effect["delta_drawdown"]
        - penalty
        - effect["placebo_floor"]
    )
    metrics = {"complement_score": score, **effect, "exposure": exposure}
    return {name: finite(value) for name, value in metrics.items()} | {"trades": float(trades)}
