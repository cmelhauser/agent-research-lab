"""The second batch of signal agents: filters, the squeeze breakout and the report."""

import argparse

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices
from test_ensemble import macro_frame

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, ensemble, ensemble_two, portfolio


def test_below_average_is_false_until_the_window_fills_then_follows_the_level():
    frame = macro_frame(300)
    flag = ensemble_two.below_average(frame, 100)
    assert flag.iloc[:99].eq(False).all()
    falling = frame.copy()
    falling["value"] = np.linspace(200, 100, len(falling))
    assert ensemble_two.below_average(falling, 100).iloc[-1]
    rising = frame.copy()
    rising["value"] = np.linspace(100, 200, len(rising))
    assert not ensemble_two.below_average(rising, 100).iloc[-1]


def test_squeeze_state_enters_on_a_breakout_after_a_squeeze_and_leaves_below_the_mean():
    rng = np.random.default_rng(0)
    wild = 100 + np.cumsum(rng.normal(0, 3, 150))  # wide bands, so later bands look narrow
    quiet = np.full(40, wild[-1]) + rng.normal(0, 0.01, 40)  # a squeeze
    breakout = quiet[-1] + np.array([5.0, 10.0, 14.0, 16.0])  # closes above the upper band
    fall = np.linspace(breakout[-1], breakout[-1] - 40, 20)  # then below the 20-day mean
    state = ensemble_two.squeeze_state(pd.Series(np.concatenate([wild, quiet, breakout, fall])))
    assert state.iloc[:150].sum() == 0
    assert state.iloc[190:194].max() == 1.0
    assert state.iloc[-1] == 0.0
    assert (
        ensemble_two.squeeze_state(pd.Series(np.linspace(100, 101, 200))).sum() == 0
    )  # no squeeze, no entry


def two_coins(n=1300):
    return prices(n, seed=1), prices(n, seed=2)


def filter_series(n=1700):
    return {
        dataset: macro_frame(n, seed=i)
        for i, (dataset, _) in enumerate(ensemble_two.FILTERS.values(), start=5)
    }


def test_filter_leg_trades_both_coins_while_the_series_is_low():
    btc, eth = two_coins()
    leg = ensemble_two.filter_leg(btc, eth, macro_frame(1700), 100, Costs(5.0, 5.0))
    assert leg.held.between(0.0, 1.0).all()
    assert leg.returns.index.equals(leg.held.index)
    assert leg.held.max() > 0


def test_legs_cover_the_candidate_and_every_agent_from_the_start_date():
    btc, eth = two_coins()
    legs = ensemble_two.build_legs(btc, eth, filter_series(), Costs(5.0, 5.0))
    assert list(legs) == [portfolio.CANDIDATE, *ensemble_two.AGENTS]
    assert len({len(leg.returns) for leg in legs.values()}) == 1
    assert all(leg.returns.index.min() >= ensemble_two.START for leg in legs.values())


def test_the_study_description_matches_the_pre_registration():
    study = ensemble_two.SECOND
    assert study.n_trials == 36
    assert study.agents == ensemble_two.AGENTS
    assert "preregistration-ensemble-two" in study.prereg
    assert ensemble.FIRST.n_trials == 31


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth = two_coins(1700)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    for dataset, frame in filter_series().items():
        store.write(dataset, frame, [EVENT_TIME])
    out = tmp_path / "e2.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "ensemble-two", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "second batch" in text
    assert "DSR at 36 trials" in text
    assert ensemble_two.ensemble_two_report(store, argparse.Namespace()).startswith(
        "# Ensemble study, second"
    )
