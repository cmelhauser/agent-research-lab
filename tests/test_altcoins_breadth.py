"""The aligned breadth agent: lag parameter, causality of the aligned flag, and the report."""

import argparse

import numpy as np
import pandas as pd
from test_altcoins import frames
from test_classical import prices

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import altcoins
from lab.research import altcoins_breadth as ab


def test_the_lag_sets_when_a_flag_becomes_available():
    four = {k: prices(300, seed=i) for i, k in enumerate("ABCD", start=1)}
    unaligned, _ = altcoins.breadth_series(four)
    aligned, flag = altcoins.breadth_series(four, lag_days=0)
    assert (unaligned[AVAILABLE_AT] - unaligned[EVENT_TIME]).eq(pd.Timedelta(days=1)).all()
    assert (aligned[AVAILABLE_AT] - aligned[EVENT_TIME]).eq(pd.Timedelta(0)).all()
    assert len(aligned) == len(flag)


def test_the_aligned_agent_is_causal_and_differs_from_the_lagged_one():
    full = frames()
    cut = {k: v.iloc[:1200].reset_index(drop=True) for k, v in full.items()}
    whole = altcoins.breadth_leg(full, altcoins.COSTS, lag_days=0)
    part = altcoins.breadth_leg(cut, altcoins.COSTS, lag_days=0)
    shared = part.held.index[:-2]  # the last bars' fills depend on the next open
    assert np.allclose(whole.held.reindex(shared), part.held.reindex(shared))
    lagged = altcoins.breadth_leg(full, altcoins.COSTS)
    assert not np.allclose(whole.held.reindex(lagged.held.index).fillna(0), lagged.held)


def test_the_report_runs_end_to_end(tmp_path):
    store = Store(tmp_path / "data")
    for i, dataset in enumerate(altcoins.COIN_DATASETS.values(), start=1):
        store.write(dataset, prices(1500, seed=i), [EVENT_TIME])
    text = ab.breadth_aligned_report(store, argparse.Namespace())
    assert text.startswith("# The aligned `breadth` agent")
    assert "breadth-aligned" in text
    assert "Deflated Sharpe at 70 trials" in text


def test_a_qualifying_variant_is_named(monkeypatch, tmp_path):
    store = Store(tmp_path / "data")
    for i, dataset in enumerate(altcoins.COIN_DATASETS.values(), start=1):
        store.write(dataset, prices(1500, seed=i), [EVENT_TIME])
    real = ab.judge_all

    def always(returns, names, n_trials):
        return [j._replace(risk_reducer=True) for j in real(returns, names, n_trials)]

    monkeypatch.setattr(ab, "judge_all", always)
    assert "**Qualifies:" in ab.breadth_aligned_report(store, argparse.Namespace())
