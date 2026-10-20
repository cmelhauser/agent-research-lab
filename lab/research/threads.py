"""The common threads and differences among the agents (descriptive, no trials).

Reads the pool's daily returns and positions before 2025 and reports: which agents vote alike (and so form
a thread), whether the size of the consensus has said anything about the next day, when dissenting agents
paid, which agents lead the others into a trend, and which regimes each agent works in. It selects nothing:
the tables are the evidence base for the memory-swarm design in docs/research/preregistration-memory.md.
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform

from lab.backtest.metrics import annualized_sharpe
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import DAILY, PER_YEAR
from lab.research.gate import state_features
from lab.research.pool import agent_book
from lab.research.report import markdown_table
from lab.research.split import training

VOTE_MIN = 0.05  # held exposure above this counts as a long vote
THREADS = 4
LAGS = range(-10, 11)
BUCKETS = ((0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01))
CONTEXTS = ("trend up, calm", "trend up, volatile", "trend down, calm", "trend down, volatile")


def votes(held: pd.DataFrame) -> pd.DataFrame:
    """1 while an agent holds a position, 0 while it is flat."""
    return (held > VOTE_MIN).astype(float)


def agreement(v: pd.DataFrame) -> pd.DataFrame:
    """The share of days each pair of agents votes the same way."""
    values = v.to_numpy()
    same = (values[:, :, None] == values[:, None, :]).mean(axis=0)
    return pd.DataFrame(same, index=v.columns, columns=v.columns)


def threads(a: pd.DataFrame, k: int = THREADS) -> pd.Series:
    """Thread ids (0..m-1) of the agents by average linkage on one minus their agreement."""
    distance = (1.0 - a.to_numpy()).clip(min=0.0)
    np.fill_diagonal(distance, 0.0)
    ids = fcluster(linkage(squareform(distance, checks=False), method="average"), k, criterion="maxclust")
    return pd.Series(pd.factorize(ids)[0], index=a.index)


def consensus_rows(v: pd.DataFrame, market: pd.Series, swarm: pd.Series) -> list[list[object]]:
    """What the size of the consensus (share of agents long) went with on the same day."""
    share = v.mean(axis=1)
    rows = []
    for low, high in BUCKETS:
        inside = (share >= low) & (share < high)
        if inside.sum() > 1:
            m, s = market[inside], swarm[inside]
            rows.append(
                [
                    f"{low:.0%} to {min(high, 1.0):.0%} long",
                    int(inside.sum()),
                    float(m.mean()),
                    float((m > 0).mean()),
                    float(s.mean()),
                ]
            )
    return rows


def dissent_rows(v: pd.DataFrame, market: pd.Series) -> list[list[object]]:
    """Per agent: how often it votes against the majority and what that paid (the vote difference from the
    majority times the day's market return, so positive means the dissent was right)."""
    majority = (v.mean(axis=1) >= 0.5).astype(float)
    rows = []
    for name in v.columns:
        against = v[name] != majority
        edge = ((v[name] - majority) * market)[against]
        rows.append(
            [name, float(against.mean()), int(against.sum()), float(edge.mean()) if against.any() else 0.0]
        )
    return rows


def lead_lag(v: pd.DataFrame) -> pd.Series:
    """Per agent, the lag (days) at which its vote best matches the rest of the swarm; positive: it leads."""
    out = {}
    for name in v.columns:
        rest = v.drop(columns=name).mean(axis=1)
        scores = pd.Series({lag: v[name].corr(rest.shift(-lag)) for lag in LAGS})
        out[name] = int(scores.idxmax()) if scores.notna().any() else LAGS[0]
    return pd.Series(out)


def contexts_from(x: pd.DataFrame) -> pd.Series:
    """Each day's context from the state features: 60-day trend sign and whether 20-day volatility is above
    its expanding median, shifted one day so it is known at the previous close."""
    calm = x["vol20"] <= x["vol20"].expanding().median()
    up = x["ret60"] > 0
    label = np.where(up, np.where(calm, CONTEXTS[0], CONTEXTS[1]), np.where(calm, CONTEXTS[2], CONTEXTS[3]))
    return pd.Series(label, index=x.index).shift(1).dropna()


def contexts(close: pd.Series, index: pd.Index) -> pd.Series:
    """The contexts of the days in `index` from BTC closes."""
    return contexts_from(state_features(close, close.pct_change()).reindex(index))


def context_rows(returns: pd.DataFrame, context: pd.Series) -> tuple[list[list[object]], list[list[object]]]:
    """Days per context, and each agent's annualised Sharpe in each context."""
    counts = [[c, int((context == c).sum())] for c in CONTEXTS]
    rows = []
    for name in returns.columns:
        row: list[object] = [name]
        for c in CONTEXTS:
            r = returns.loc[context.index[context == c], name]
            row.append(annualized_sharpe(r, PER_YEAR) if len(r) > 30 and r.std() > 0 else float("nan"))
        rows.append(row)
    return counts, rows


def threads_report(store: Store, _args: argparse.Namespace) -> str:
    """The descriptive tables on the pre-2025 pool."""
    returns, held = agent_book(store)
    v = votes(held)
    bars = training(store.read(DAILY)).sort_values(EVENT_TIME)
    close = pd.Series(
        bars["close"].astype(float).to_numpy(),
        index=pd.DatetimeIndex(pd.to_datetime(bars[EVENT_TIME], utc=True)),
    ).reindex(returns.index)
    market = close.pct_change().fillna(0.0)
    a = agreement(v)
    ids = threads(a)
    groups = [
        [t, ", ".join(ids.index[ids == t]), float(a.loc[ids == t, ids == t].to_numpy().mean())]
        for t in sorted(set(ids))
    ]
    context = contexts(close, returns.index)
    counts, ctx_rows = context_rows(returns, context)
    leads = lead_lag(v)
    return "\n\n".join(
        [
            "# Common threads and differences among the agents",
            "Generated by `lab research threads`. Descriptive, no trials, nothing selected. "
            f"{returns.shape[1]} agents with a position, {len(returns)} days from "
            f"{returns.index.min():%Y-%m-%d} to {returns.index.max():%Y-%m-%d}; BTC buy and hold is the "
            "market. Data before 2025 only. "
            "A vote is a long position held that day. These tables are the evidence base for "
            "`docs/research/preregistration-memory.md`; reading them is exploration on the development "
            "data, so anything built on them is counted as trials there.",
            "## Threads: agents that vote alike (average linkage on the share of days they disagree)",
            markdown_table(["thread", "agents", "mean pairwise agreement inside"], groups),
            "## Does the size of the consensus say anything? (same-day market return and swarm return)",
            markdown_table(
                ["share of agents long", "days", "mean BTC return", "share of up days", "mean swarm return"],
                consensus_rows(v, market, returns.mean(axis=1)),
            ),
            "## Dissent: how often an agent votes against the majority and whether it paid",
            markdown_table(
                ["agent", "share of days against", "days", "mean edge when against"], dissent_rows(v, market)
            ),
            "## Who leads whom: the lag (days) at which an agent's vote best matches the rest "
            "(positive leads; slow filters hit the edge of the range, so read it loosely)",
            markdown_table(
                ["agent", "lag"], [[n, int(lag)] for n, lag in leads.sort_values(ascending=False).items()]
            ),
            "## When each agent works: annualised Sharpe by context (known at the previous close)",
            markdown_table(["context", "days"], counts),
            markdown_table(["agent", *CONTEXTS], ctx_rows),
        ]
    )
