"""The CFD-proxy trend sleeve: positions, costs, swaps, calendar paths, the bootstrap and the conditions."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from test_classical import prices

from lab.data.store import EVENT_TIME, Store
from lab.research import cfd_sleeve
from lab.research.cfd_sleeve import Evidence
from lab.research.diversifiers import DATASET
from lab.research.prop import Paths
from lab.research.split import HOLDOUT_START


def business_bars(days=700, seed=3):
    """Four instruments on business days with a steady drift, so the rule is long for long stretches."""
    out = {}
    index = pd.bdate_range("2018-01-02", periods=days, tz="UTC")
    for i, name in enumerate(cfd_sleeve.INSTRUMENTS):
        rng = np.random.default_rng(seed + i)
        close = 100 * np.exp(np.cumsum(0.0008 + rng.normal(0, 0.01, days)))
        out[name] = pd.DataFrame({"close": close, "low": close * 0.99}, index=index)
    return out


def equal_weights(names=None):
    names = tuple(names or cfd_sleeve.INSTRUMENTS)
    return {n: 1.0 / len(names) for n in names}


def test_the_swap_is_the_held_fraction_times_the_nights_times_the_rate_and_weekends_count_three():
    bars = business_bars()
    free = cfd_sleeve.build_sleeve(bars, equal_weights(), 0.0)
    paid = cfd_sleeve.build_sleeve(bars, equal_weights(), 5.0)
    nights = free.returns.index.to_series().diff().dt.days
    nights.iloc[0] = 1
    expected = paid.held * nights * 5e-4
    assert (free.returns - paid.returns).to_numpy() == pytest.approx(expected.to_numpy())
    mondays = [d for d in free.returns.index if d.dayofweek == 0 and paid.held[d] > 0]
    assert mondays
    assert (free.returns[mondays[0]] - paid.returns[mondays[0]]) == pytest.approx(
        paid.held[mondays[0]] * 3 * 5e-4
    )
    assert (paid.held >= 0).all()
    assert paid.held.max() <= 1.0 + 1e-12


def test_a_change_of_position_costs_the_weight_times_five_basis_points_and_the_first_day_is_dropped():
    bars = business_bars()
    free = cfd_sleeve.build_sleeve(bars, equal_weights(), 0.0, per_side=0.0)
    costly = cfd_sleeve.build_sleeve(bars, equal_weights(), 0.0)
    assert (free.returns - costly.returns).min() >= -1e-15
    assert (free.returns - costly.returns).max() > 0
    assert free.returns.index[0] == bars["gold"].index[1]
    assert (costly.worst <= costly.returns + 1e-15).all()


def test_the_rule_acts_two_bars_after_it_is_seen_and_a_flat_start_earns_nothing():
    sleeve = cfd_sleeve.build_sleeve(business_bars(), {"gold": 1.0}, 0.0)
    assert (sleeve.returns.iloc[:45] == 0.0).all()  # the 50-day average and the delay come first
    assert sleeve.held.iloc[:45].max() == 0.0
    assert sleeve.held.max() > 0.0


def test_the_sleeve_sits_on_the_calendar_with_zeros_on_closed_days():
    bars = business_bars(days=60)
    sleeve = cfd_sleeve.build_sleeve(bars, equal_weights(), 1.4)
    index = pd.date_range(bars["gold"].index[0], periods=84, freq="D", tz="UTC")
    on = cfd_sleeve.paths_on(sleeve, index)
    weekend = index.to_series().dt.weekday.ge(5).to_numpy()
    assert (on.daily[weekend] == 0.0).all()
    assert (on.lows <= on.closes + 1e-15).all()
    assert on.per_side == cfd_sleeve.PER_SIDE


def test_the_mix_is_the_weighted_sum_of_every_array_and_keeps_the_swarms_cost():
    swarm = Paths(
        np.array([0.02, -0.01]),
        np.ones((2, 24)) * 0.01,
        np.ones((2, 24)) * -0.02,
        np.array([0.001, 0.0]),
        0.003,
    )
    sleeve = Paths(
        np.array([0.0, 0.04]), np.ones((2, 24)) * 0.0, np.ones((2, 24)) * -0.04, np.array([0.0, 0.0]), 0.0005
    )
    mixed = cfd_sleeve.mix(swarm, sleeve)
    assert mixed.daily == pytest.approx([0.015, 0.0025])
    assert mixed.lows[0, 0] == pytest.approx(0.75 * -0.02 + 0.25 * -0.04)
    assert mixed.closes[1, 5] == pytest.approx(0.75 * 0.01)
    assert mixed.funding == pytest.approx([0.00075, 0.0])
    assert mixed.per_side == 0.003
    assert cfd_sleeve.mix(swarm, sleeve, 0.0).daily == pytest.approx(swarm.daily)


def test_the_bootstrap_is_repeatable_positive_for_a_steady_gain_and_zero_for_no_spread():
    rng = np.random.default_rng(1)
    steady = pd.Series(0.002 + rng.normal(0, 0.004, 800))
    low = cfd_sleeve.bootstrap_low(steady)
    assert low > 0
    assert low == cfd_sleeve.bootstrap_low(steady)
    assert low < cfd_sleeve.sharpe_of(steady) * 1.5
    assert cfd_sleeve.bootstrap_low(pd.Series(np.zeros(100))) == 0.0
    losing = pd.Series(-0.002 + rng.normal(0, 0.004, 800))
    assert cfd_sleeve.bootstrap_low(losing) < 0


def evidence(**changes):
    base = {
        "swap": 1.4,
        "sharpe": 0.5,
        "bootstrap_low": 0.1,
        "correlation": 0.1,
        "swarm_sharpe": 1.4,
        "mix_sharpe": 1.5,
        "swarm_drawdown": 0.28,
        "mix_drawdown": 0.25,
        "prop": [(0.5, 0.20, 0.22, 0.49, 0.45), (1.0, 0.17, 0.17, 0.24, 0.24)],
    }
    return Evidence(**{**base, **changes})


@pytest.mark.parametrize(
    ("changes", "failing"),
    [
        ({}, None),
        ({"bootstrap_low": -0.01}, "standalone"),
        ({"sharpe": -0.1}, "standalone"),
        ({"correlation": 0.31}, "diversifying"),
        ({"correlation": -0.31}, "diversifying"),
        ({"mix_sharpe": 1.39}, "marginal_returns"),
        ({"mix_drawdown": 0.29}, "marginal_returns"),
        ({"prop": [(0.5, 0.20, 0.19, 0.49, 0.45)]}, "marginal_prop"),
        ({"prop": [(0.5, 0.20, 0.22, 0.49, 0.50)]}, "marginal_prop"),
    ],
    ids=["all-pass", "boot", "negative", "corr-high", "corr-low", "sharpe", "drawdown", "pass-rate", "stuck"],
)
def test_each_condition_fails_on_its_own_boundary(changes, failing):
    found = evidence(**changes)
    conditions = ("standalone", "diversifying", "marginal_returns", "marginal_prop")
    assert {c: getattr(found, c) for c in conditions} == {c: c != failing for c in conditions}
    assert found.joins is (failing is None)
    assert cfd_sleeve.flags(found) == ["no" if c == failing else "yes" for c in conditions]


def test_conditions_with_exact_ties_pass():
    tie = evidence(
        correlation=0.30,
        mix_sharpe=1.4,
        swarm_sharpe=1.4,
        mix_drawdown=0.28,
        prop=[(0.5, 0.2, 0.2, 0.5, 0.5)],
    )
    assert tie.joins


def build_store(root, days=2600):
    store = Store(root / "data")
    for i, ticker in enumerate(cfd_sleeve.INSTRUMENTS.values()):
        frame = prices(days, seed=10 + i, drift=0.0004)
        store.write(DATASET.format(ticker), frame, [EVENT_TIME])
    return store


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return build_store(tmp_path_factory.mktemp("cfd"))


@pytest.fixture(scope="module")
def swarm_row():
    index = pd.date_range("2018-01-01", "2024-12-31", freq="D", tz="UTC")
    rng = np.random.default_rng(9)
    returns = pd.Series(rng.normal(0.0015, 0.02, len(index)), index=index)
    return SimpleNamespace(returns=returns, paths=Paths.from_daily(returns.to_numpy(), per_side=0.003))


def test_bars_are_cut_at_the_holdout_and_cover_the_four_instruments(store):
    bars = cfd_sleeve.load_bars(store)
    assert list(bars) == list(cfd_sleeve.INSTRUMENTS)
    assert all(frame.index.max() < HOLDOUT_START for frame in bars.values())
    assert list(bars["gold"].columns) == ["close", "low"]


def test_prop_rows_compare_the_swarm_with_the_mix_at_every_size():
    rng = np.random.default_rng(4)
    swarm = Paths.from_daily(rng.normal(0.002, 0.012, 700), per_side=0.003)
    sleeve = Paths.from_daily(rng.normal(0.0, 0.002, 700), per_side=0.0005)
    rows = cfd_sleeve.prop_rows(swarm, sleeve)
    assert [r[0] for r in rows] == list(cfd_sleeve.SIZES)
    assert all(0.0 <= value <= 1.0 for r in rows for value in r[1:] if not np.isnan(value))


def test_evidence_runs_end_to_end_on_stored_bars(store, swarm_row):
    bars = cfd_sleeve.load_bars(store)
    found = cfd_sleeve.evidence(bars, swarm_row, cfd_sleeve.BASE_SWAP)
    assert found.swap == 1.4
    assert -1.0 <= found.correlation <= 1.0
    assert len(found.prop) == len(cfd_sleeve.SIZES)
    assert found.swarm_drawdown > 0
    cheap = cfd_sleeve.evidence(bars, swarm_row, 0.0)
    assert cheap.sharpe >= found.sharpe


def test_the_descriptive_tables_have_one_row_per_instrument_firm_and_year(store, swarm_row):
    bars = cfd_sleeve.load_bars(store)
    assert [r[0] for r in cfd_sleeve.by_instrument(bars)] == list(cfd_sleeve.INSTRUMENTS)
    firms = cfd_sleeve.by_firm(bars)
    assert [r[0] for r in firms] == ["HyroTrader", "Breakout", "the other five surveyed firms"]
    assert firms[1][1] == "S&P 500, silver, crude oil"
    years = cfd_sleeve.by_year(bars, swarm_row)
    assert [r[0] for r in years] == sorted({d.year for d in swarm_row.returns.index})
    series = pd.Series([0.01] * 5 + [-0.1] + [0.0] * 30)
    assert cfd_sleeve.worst_20_day(series) == pytest.approx(-0.1)  # the window that starts at the loss


@pytest.mark.parametrize(
    ("joins", "words"),
    [
        ((True, True), "also passes"),
        ((True, False), "firm-specific"),
        ((False, False), "does not pass all four"),
    ],
    ids=["passes-everywhere", "firm-specific", "fails"],
)
def test_the_report_states_the_verdict_each_way(monkeypatch, store, swarm_row, joins, words):
    base_joins, risky_joins = joins
    monkeypatch.setattr(cfd_sleeve, "build_rows", lambda _store: [swarm_row])

    def fake(_bars, _row, swap):
        joins = base_joins if swap != cfd_sleeve.SWAPS[-1] else risky_joins
        return evidence(swap=swap, mix_sharpe=1.5 if joins else 1.0)

    monkeypatch.setattr(cfd_sleeve, "evidence", fake)
    text = cfd_sleeve.cfd_sleeve_report(store, None)
    assert words in text
    assert "trial 95" in text
    assert "## Worst 20 days" in text
    assert "HyroTrader" in text
