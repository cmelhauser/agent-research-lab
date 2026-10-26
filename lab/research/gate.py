"""The gate: cluster the agents by how they behave together and learn when to trust each cluster.

Pre-registered in docs/research/preregistration-gate.md before any result was computed (trials 75 to 77).
Everything is walk-forward: every 60 days the clusters and models are refitted on data before that day, and a
day's weights use only information known at the previous close. Pre-2025 data only.
"""

from __future__ import annotations

import argparse
from typing import NamedTuple

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR, cagr
from lab.research.moments import annual_vol, judge_all
from lab.research.pool import agent_returns
from lab.research.portfolio import yearly_rows
from lab.research.report import markdown_table
from lab.research.split import training

CLUSTERS, REFIT, HORIZON, LOOKBACK = 4, 60, 5, 60
EVAL_START = pd.Timestamp("2021-01-01", tz="UTC")
COST, BLEND, RIDGE, TREES, SHRINK = 0.0005, 0.5, 10.0, 50, 0.1
N_TRIALS, PLACEBOS, MAX_P = 77, 500, 0.05
VARIANTS = ("gate-trailing", "gate-ridge", "gate-boost")
SWARM = "swarm-4"
ALL = "all-agents"
MEMBERS = ("incumbent", "btc+eth-ensemble", "dollar-weak")
SLEEVES = ("defensive-trend", "faber-4", "managed-futures")
THRESHOLDS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)


def state_features(close: pd.Series, mix: pd.Series) -> pd.DataFrame:
    """The six state features known at each day's close."""
    r = close.pct_change()
    vol20, vol120 = r.rolling(20).std(), r.rolling(120).std()
    return pd.DataFrame(
        {
            "ret20": close / close.shift(20) - 1.0,
            "ret60": close / close.shift(60) - 1.0,
            "vol20": vol20,
            "vol_ratio": vol20 / vol120,
            "drawdown": close / close.rolling(100).max() - 1.0,
            "mix20": mix.rolling(20).mean(),
        }
    )


def cluster_labels(train: pd.DataFrame, k: int = CLUSTERS) -> np.ndarray:
    """Cluster ids (0..m-1) of the columns by average linkage on sqrt(0.5 x (1 - correlation))."""
    distance = np.sqrt(0.5 * (1.0 - train.corr().fillna(0.0).to_numpy()).clip(min=0.0))
    np.fill_diagonal(distance, 0.0)
    ids = fcluster(linkage(squareform(distance, checks=False), method="average"), k, criterion="maxclust")
    return pd.factorize(ids)[0]


def cluster_frame(returns: pd.DataFrame, labels: np.ndarray) -> pd.DataFrame:
    """Each cluster's equal-weight mean return."""
    return pd.DataFrame({c: returns.loc[:, labels == c].mean(axis=1) for c in range(labels.max() + 1)})


def fit_ridge(x: np.ndarray, y: np.ndarray):
    """Ridge on standardised features; returns a predictor."""
    mean, std = x.mean(axis=0), x.std(axis=0) + 1e-12
    z, centre = (x - mean) / std, y.mean()
    weights = np.linalg.solve(z.T @ z + RIDGE * np.eye(z.shape[1]), z.T @ (y - centre))
    return lambda q: centre + ((q - mean) / std) @ weights


def fit_stumps(x: np.ndarray, y: np.ndarray):
    """Gradient boosting with depth-1 trees (stumps); returns a predictor."""
    base = float(y.mean())
    residual, stumps = y - base, []
    cuts = [np.quantile(x[:, j], THRESHOLDS) for j in range(x.shape[1])]
    for _ in range(TREES):
        best = (np.inf, 0, 0.0, 0.0, 0.0)
        for j, column in enumerate(cuts):
            for cut in column:
                left = x[:, j] <= cut
                if left.all() or not left.any():
                    continue
                a, b = residual[left].mean(), residual[~left].mean()
                error = ((residual - np.where(left, a, b)) ** 2).sum()
                if error < best[0]:
                    best = (error, j, cut, a, b)
        _, j, cut, a, b = best
        residual = residual - SHRINK * np.where(x[:, j] <= cut, a, b)
        stumps.append((j, cut, a, b))

    def predict(q: np.ndarray) -> np.ndarray:
        """The boosted stumps' prediction for each row of `q`."""
        out = np.full(len(q), base)
        for j, cut, a, b in stumps:
            out += SHRINK * np.where(q[:, j] <= cut, a, b)
        return out

    return predict


def scores_for(variant: str, cr: pd.DataFrame, x: pd.DataFrame, block: pd.Index, cutoff: int) -> pd.DataFrame:
    """Each cluster's score on the block's days, from information before each day (rows before `cutoff`
    train the models, and a model's 5-day target must already be known at the cutoff)."""
    if variant == VARIANTS[0]:
        trailing = cr.rolling(LOOKBACK).mean() / cr.rolling(LOOKBACK).std()
        return trailing.shift(1).loc[block]
    usable = x.iloc[: cutoff - HORIZON]
    target = cr.rolling(HORIZON).sum().shift(-HORIZON).iloc[: cutoff - HORIZON]
    ok = usable.notna().all(axis=1).to_numpy()
    query = x.shift(1).loc[block]
    fit = fit_ridge if variant == VARIANTS[1] else fit_stumps
    out = pd.DataFrame(np.nan, index=block, columns=cr.columns)
    live = query.notna().all(axis=1).to_numpy()
    for c in cr.columns:
        predict = fit(usable.to_numpy()[ok], target[c].to_numpy()[ok])
        out.loc[live, c] = predict(query.to_numpy()[live])
    return out


def cluster_weights(scores: pd.DataFrame) -> pd.DataFrame:
    """0.5 x equal + 0.5 x the positive part of the score, normalised (equal where none is positive)."""
    equal = 1.0 / scores.shape[1]
    positive = scores.clip(lower=0.0).fillna(0.0)
    total = positive.sum(axis=1)
    trust = positive.div(total.where(total > 0, 1.0), axis=0)
    trust[total <= 0] = equal
    return BLEND * equal + (1.0 - BLEND) * trust


class Walk(NamedTuple):
    """A variant's agent weights on the evaluation days and the last refit's clusters."""

    weights: pd.DataFrame
    labels: np.ndarray


def walk_forward(
    variant: str, returns: pd.DataFrame, x: pd.DataFrame, begin: pd.Timestamp | None = None
) -> Walk:
    """Refit every REFIT days on data before the block and weight each day of the block."""
    days = np.flatnonzero(returns.index >= (EVAL_START if begin is None else begin))
    frames, labels = [], np.zeros(returns.shape[1], dtype=int)
    for start in days[::REFIT]:
        block = returns.index[start : start + REFIT]
        labels = cluster_labels(returns.iloc[:start])
        cr = cluster_frame(returns, labels)
        weights = cluster_weights(scores_for(variant, cr, x, block, start))
        size = pd.Series(labels).value_counts()
        agent = pd.DataFrame({a: weights[labels[i]] / size[labels[i]] for i, a in enumerate(returns.columns)})
        frames.append(agent)
    return Walk(pd.concat(frames), labels)


def net_returns(weights: pd.DataFrame, returns: pd.DataFrame) -> pd.Series:
    """Weighted agent returns less COST per unit of weight change (day one trades from equal weights)."""
    held = returns.loc[weights.index]
    previous = weights.shift(1)
    previous.iloc[0] = 1.0 / weights.shape[1]
    return (weights * held).sum(axis=1) - COST * (weights - previous).abs().sum(axis=1)


def placebo_p(
    weights: pd.DataFrame, returns: pd.DataFrame, actual: float, draws: int = PLACEBOS, rolled: bool = False
) -> float:
    """How often a time-shuffled copy of the weight vectors gives a Sharpe at least the real one.

    The pre-registered placebo permutes the order of the vectors; `rolled=True` instead shifts them around
    the calendar by a random offset, which keeps their smoothness (and so their turnover cost).
    """
    rng = np.random.default_rng(0)
    values, hits = weights.to_numpy(), 0
    for _ in range(draws):
        order = (
            np.roll(np.arange(len(values)), int(rng.integers(REFIT, len(values) - REFIT)))
            if rolled
            else rng.permutation(len(values))
        )
        shuffled = pd.DataFrame(values[order], index=weights.index, columns=weights.columns)
        hits += annualized_sharpe(net_returns(shuffled, returns), PER_YEAR) >= actual
    return float((hits + 1) / (draws + 1))


def baselines(returns: pd.DataFrame, begin: pd.Timestamp = EVAL_START) -> pd.DataFrame:
    """The current swarm, every agent equal, and the candidate on the evaluation days."""
    swarm = pd.concat(
        [returns[list(MEMBERS)], returns[list(SLEEVES)].mean(axis=1).rename("etf")], axis=1
    ).mean(axis=1)
    frame = pd.DataFrame(
        {SWARM: swarm, ALL: returns.mean(axis=1), "btc+eth-ensemble": returns["btc+eth-ensemble"]}
    )
    return frame[frame.index >= begin]


def stats_row(name: str, returns: pd.Series) -> list[object]:
    """Sharpe, volatility, maximum drawdown and CAGR."""
    return [
        name,
        annualized_sharpe(returns, PER_YEAR),
        annual_vol(returns),
        max_drawdown(returns),
        cagr(returns),
    ]


def earns_trust(judged, sharpe: float, sharpe_all: float, p: float) -> bool:
    """The three pre-registered conditions: the replacement or risk-reducer rule against the swarm, a higher
    Sharpe than every agent equal, and a timing placebo p-value of at most 0.05."""
    return bool((judged.verdict.qualifies or judged.risk_reducer) and sharpe > sharpe_all and p <= MAX_P)


def features_for(store: Store, returns: pd.DataFrame, holdout: bool = False) -> pd.DataFrame:
    """The state features for a pool's returns: BTC daily bars (pre-2025 unless `holdout`), the pool's mix."""
    bars = store.read(DAILY)
    bars = (bars if holdout else training(bars)).sort_values(EVENT_TIME)
    close = pd.Series(
        bars["close"].astype(float).to_numpy(),
        index=pd.DatetimeIndex(pd.to_datetime(bars[EVENT_TIME], utc=True)),
    )
    return state_features(close.reindex(returns.index), returns.mean(axis=1))


def load(store: Store, holdout: bool = False) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The agent pool's returns and the state features (BTC daily bars); pre-2025 unless `holdout`."""
    returns = agent_returns(store, cut=lambda frame: frame, end=None) if holdout else agent_returns(store)
    return returns, features_for(store, returns, holdout)


def gate_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    returns, features = load(store)
    base = baselines(returns)
    walks = {v: walk_forward(v, returns, features) for v in VARIANTS}
    nets = {v: net_returns(w.weights, returns) for v, w in walks.items()}
    frame = pd.concat([base, pd.DataFrame(nets)], axis=1).dropna()
    judged = {j.verdict.name: j for j in judge_all(frame[[SWARM, *VARIANTS]], VARIANTS, N_TRIALS, base=SWARM)}
    sharpes = {c: annualized_sharpe(frame[c], PER_YEAR) for c in frame}
    ps = {v: placebo_p(walks[v].weights, returns, sharpes[v]) for v in VARIANTS}
    rolled = {v: placebo_p(walks[v].weights, returns, sharpes[v], rolled=True) for v in VARIANTS}
    trusted = [v for v in VARIANTS if earns_trust(judged[v], sharpes[v], sharpes[ALL], ps[v])]
    decision = (
        "**Earns the swarm's trust: "
        + ", ".join(f"`{v}`" for v in trusted)
        + ".** A one-shot holdout is pre-registered next."
        if trusted
        else "**No variant earns the swarm's trust**, so the swarm keeps equal votes."
    )
    last = pd.Series(walks[VARIANTS[1]].labels, index=returns.columns)
    clusters = [[c, ", ".join(last.index[last == c])] for c in sorted(set(last))]
    return "\n\n".join(
        [
            "# The gate: clusters of agents and when to trust them",
            "Generated by `lab research gate`. Pre-registered in `docs/research/preregistration-gate.md` "
            f"before any result was computed (trials 75 to 77, Deflated Sharpe at {N_TRIALS}). "
            f"{returns.shape[1]} agents, {len(frame)} evaluation days from {frame.index.min():%Y-%m-%d} to "
            f"{frame.index.max():%Y-%m-%d}, walk-forward with a refit every {REFIT} days, 5 bps per unit of "
            "weight change. Data before 2025-01-01 only.",
            decision,
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [stats_row(c, frame[c]) for c in frame],
            ),
            "## Against the current swarm, and the timing placebo",
            markdown_table(
                [
                    "variant",
                    "P(Sharpe > swarm)",
                    "drawdown no larger",
                    "DSR",
                    "vol ratio",
                    "replaces",
                    "risk reducer",
                    "beats all-agents",
                    "placebo p (shuffled)",
                    "placebo p (rolled, descriptive)",
                    "earns trust",
                ],
                [
                    [
                        v,
                        judged[v].verdict.p_better,
                        judged[v].verdict.drawdown_ok,
                        judged[v].verdict.dsr,
                        judged[v].vol_ratio,
                        judged[v].verdict.qualifies,
                        judged[v].risk_reducer,
                        sharpes[v] > sharpes[ALL],
                        ps[v],
                        rolled[v],
                        v in trusted,
                    ]
                    for v in VARIANTS
                ],
            ),
            "The pre-registered placebo shuffles the order of the weight vectors, which also destroys their "
            "smoothness and so charges far more turnover cost than the real weights pay; its p-value is "
            "therefore close to its minimum for any smooth gate and says little. The rolled placebo keeps "
            "the weights' smoothness and is shown for information only; the decision uses the "
            "pre-registered one.",
            "## The clusters at the last refit (descriptive)",
            markdown_table(["cluster", "agents"], clusters),
            "## Sharpe by calendar year",
            markdown_table(["year", *frame.columns], yearly_rows(frame)),
        ]
    )
