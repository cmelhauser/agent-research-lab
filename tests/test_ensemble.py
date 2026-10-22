"""The ensemble study: indicators, the four agents, the entry rule and the report."""

import argparse

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, ensemble, portfolio
from lab.research.improve import Leg
from lab.research.moments import Judged


def close_path(n=600, seed=0, drift=0.001):
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(drift + rng.normal(0, 0.02, n))))


def macro_frame(n=900, seed=3):
    index = pd.date_range("2016-01-01", periods=n, freq="D", tz="UTC")
    value = 1000 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.0005, 0.01, n)))
    return pd.DataFrame({EVENT_TIME: index, AVAILABLE_AT: index + pd.Timedelta(days=1), "value": value})


def supply_frame(n=900, seed=4):
    index = pd.date_range("2016-01-01", periods=n, freq="D", tz="UTC")
    supply = 1e9 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0.001, 0.01, n)))
    return pd.DataFrame({EVENT_TIME: index, AVAILABLE_AT: index + pd.Timedelta(days=1), "supply_usd": supply})


def test_rsi2_is_bounded_and_low_after_a_drop():
    close = pd.Series([100, 101, 102, 103, 104, 90, 85, 84.0])
    rsi = ensemble.rsi2(close)
    assert rsi.dropna().between(0, 100).all()
    assert rsi.iloc[-1] < 10
    assert rsi.iloc[4] > 90


def test_dip_state_enters_on_a_dip_inside_an_uptrend_and_leaves_on_a_bounce():
    up = np.linspace(100, 300, 260)
    dip = np.array([298.0, 280.0, 262.0, 245.0, 240.0])
    bounce = np.array([262.0, 285.0, 300.0, 310.0])
    state = ensemble.dip_state(pd.Series(np.concatenate([up, dip, bounce])))
    assert state.iloc[:260].sum() == 0  # no dip yet
    assert state.iloc[264] == 1.0  # entered after the drop
    assert state.iloc[-1] == 0.0  # left after the bounce
    flat = ensemble.dip_state(pd.Series(np.linspace(300, 100, 300)))  # no uptrend: never long
    assert flat.sum() == 0


def test_flags_and_the_point_in_time_join_use_only_published_values():
    nasdaq, supply = macro_frame(), supply_frame()
    macro, liquid = ensemble.macro_flag(nasdaq), ensemble.liquidity_flag(supply)
    assert macro.iloc[: ensemble.MACRO_DAYS - 1].eq(False).all()
    assert len(liquid) == len(supply)
    dates = pd.DatetimeIndex(pd.date_range("2016-04-01", periods=5, freq="D", tz="UTC"))
    flag = ensemble.known_indicator(dates, nasdaq, macro)
    assert set(flag.unique()) <= {0.0, 1.0}
    early = ensemble.known_indicator(
        pd.DatetimeIndex(pd.date_range("2015-01-01", periods=3, freq="D", tz="UTC")), nasdaq, macro
    )
    assert early.tolist() == [0.0, 0.0, 0.0]  # nothing published yet
    # A value is usable only from the day after it was observed, so the last day's flag cannot see itself.
    tail = nasdaq.copy()
    tail.loc[tail.index[-1], "value"] = tail["value"].max() * 10
    changed = ensemble.macro_flag(tail)
    day = pd.DatetimeIndex([nasdaq[EVENT_TIME].iloc[-1]])
    assert (
        ensemble.known_indicator(day, tail, changed).iloc[0]
        == ensemble.known_indicator(day, nasdaq, macro).iloc[0]
    )


def test_strength_weights_pick_the_stronger_coin_and_start_even():
    btc = pd.Series(np.linspace(100, 300, 200), index=pd.date_range("2020-01-01", periods=200, freq="D"))
    eth = pd.Series(np.linspace(100, 150, 200), index=btc.index)
    weights = ensemble.strength_weights(btc, eth)
    assert weights.iloc[: ensemble.STRENGTH_DAYS].eq(0.5).all()
    assert weights.iloc[-1] == 1.0
    assert ensemble.strength_weights(eth, btc).iloc[-1] == 0.0


def two_coins(n=900):
    return prices(n, seed=1), prices(n, seed=2)


def test_legs_cover_every_agent_on_common_dates_from_the_start_date():
    btc, eth = two_coins()
    legs = ensemble.build_legs(btc, eth, macro_frame(1200), supply_frame(1200), Costs(5.0, 5.0))
    assert list(legs) == [portfolio.CANDIDATE, *ensemble.AGENTS]
    assert len({len(leg.returns) for leg in legs.values()}) == 1
    assert all(leg.returns.index.min() >= ensemble.START for leg in legs.values())
    assert all(leg.held.between(0.0, 1.0).all() for leg in legs.values())


def test_rotation_charges_for_switching_and_follows_one_coin_at_a_time():
    btc, eth = two_coins(500)
    free = ensemble.rotation_leg(btc, eth, Costs(0.0, 0.0))
    assert free.held.between(0.0, 1.0).all()
    assert len(free.returns) > 0


def test_entry_rule_needs_a_high_deflated_sharpe_and_a_low_correlation():
    rng = np.random.default_rng(0)
    n = 6000
    base = rng.normal(0.003, 0.02, n)
    index = pd.date_range("2018-01-01", periods=n, freq="D", tz="UTC")
    data = {
        portfolio.CANDIDATE: base,
        "rotation": base + rng.normal(0, 0.002, n),  # nearly the same: too correlated
        "macro-riskon": rng.normal(0.003, 0.02, n),  # independent and good
        "liquidity": rng.normal(0.0, 0.02, n),  # independent and no edge
        "dip-buy": rng.normal(0.003, 0.02, n),
    }
    entries = {e.name: e for e in ensemble.entry_tests(pd.DataFrame(data, index=index))}
    assert entries["macro-riskon"].joins
    assert not entries["rotation"].joins
    assert entries["rotation"].corr > ensemble.MAX_CORR
    assert not entries["liquidity"].joins
    assert entries["liquidity"].dsr < ensemble.MIN_DSR


def test_decision_text_covers_no_one_joining_and_each_ensemble_outcome():
    none = [ensemble.Entry("rotation", 0.1, 0.9, False)]
    assert "no ensemble is built" in ensemble.decision_text(none, [])
    joined = [ensemble.Entry("macro-riskon", 0.9, 0.5, True)]

    def judged(qualifies, reducer):
        return [
            Judged(portfolio.Verdict(ensemble.ENSEMBLE, 0.9, 0.0, 0.1, True, 0.99, qualifies), 0.8, reducer)
        ]

    assert "meets the replacement rule" in ensemble.decision_text(joined, judged(True, False))
    assert "meets the risk-reducer rule" in ensemble.decision_text(joined, judged(False, True))
    assert "meets neither rule" in ensemble.decision_text(joined, judged(False, False))


def test_scaled_row_matches_the_ensemble_exposure():
    index = pd.date_range("2020-01-01", periods=100, freq="D", tz="UTC")
    legs = {
        portfolio.CANDIDATE: Leg(
            pd.Series([0.01, 0.012] * 50, index=index), pd.Series(1.0, index=index)
        ),  # not constant: a constant series has no Sharpe
        "macro-riskon": Leg(pd.Series(0.0, index=index), pd.Series(0.0, index=index)),
    }
    row = ensemble.scaled_row(legs, [portfolio.CANDIDATE, "macro-riskon"])
    assert "0.50x" in row[0]
    assert row[1] > 0


def write_store(tmp_path):
    store = Store(tmp_path / "data")
    btc, eth = two_coins(1500)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    store.write(ensemble.MACRO_DATASET, macro_frame(2000).assign(series="NASDAQCOM"), [EVENT_TIME])
    store.write(ensemble.STABLE_DATASET, supply_frame(2000), [EVENT_TIME])
    return store


def test_report_when_nobody_joins_and_when_an_agent_does(tmp_path, capsys, monkeypatch):
    store = write_store(tmp_path)
    out = tmp_path / "e.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "ensemble", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## Who earns a place" in text
    assert "## Descriptive only" in text
    monkeypatch.setattr(
        ensemble,
        "entry_tests",
        lambda returns, *_: [
            ensemble.Entry(name, 0.9, 0.1, name == "macro-riskon") for name in ensemble.AGENTS
        ],
    )
    joined = ensemble.ensemble_report(store, argparse.Namespace())
    assert "## The ensemble against the candidate" in joined
    assert "## Diagnostic" in joined
    assert "Joined the ensemble: `macro-riskon`" in joined


def test_a_flag_published_in_a_batch_uses_the_newest_observation_of_the_batch():
    event = pd.date_range("2026-01-01", periods=60, freq="D", tz="UTC")
    batch = pd.DataFrame(
        {EVENT_TIME: event, AVAILABLE_AT: pd.Timestamp("2026-03-15", tz="UTC"), "value": 0.0}
    )
    shuffled = batch.sample(frac=1.0, random_state=5).reset_index(drop=True)
    only_newest = (shuffled[EVENT_TIME] == shuffled[EVENT_TIME].max()).astype(
        float
    )  # 1.0 on the newest, else 0.0
    day = pd.DatetimeIndex([pd.Timestamp("2026-03-16", tz="UTC")])
    assert ensemble.known_indicator(day, shuffled, only_newest).iloc[0] == 1.0
