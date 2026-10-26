"""Swarm variants: dedup, vol-target, parity, consensus scaling, bagged shadow, idle cash, the report."""

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_gate import agents, features
from test_threads_memory import held_for

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, gate, portfolio, variants


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(variants, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(variants, "REFIT", 40)
    monkeypatch.setattr(gate, "TREES", 4)
    monkeypatch.setattr(variants, "HOLDOUT_START", pd.Timestamp("2021-06-01", tz="UTC"))


def test_dedupe_drops_only_exact_copies():
    returns = agents(300)
    copied = returns.assign(copy=returns["alpha"], almost=returns["beta"] + 1e-6)
    out = variants.dedupe(copied)
    assert "copy" not in out.columns
    assert {"alpha", "almost", "beta"} <= set(out.columns)


def test_exposure_sums_weight_times_position_for_agents_with_a_position():
    held = pd.DataFrame({"a": [1.0, 0.0], "b": [0.5, 0.5]})
    weights = pd.DataFrame({"a": [0.5, 0.5], "b": [0.25, 0.25], "etf": [0.25, 0.25]})
    assert variants.exposure_of(weights, held).tolist() == pytest.approx([0.625, 0.125])


def test_vol_target_scales_toward_the_target_without_leverage():
    rng = np.random.default_rng(0)
    index = pd.date_range("2021-01-01", periods=120, freq="D", tz="UTC")
    calm = pd.Series(rng.normal(0.0004, 0.002, 120), index=index)
    exposure = pd.Series(0.5, index=index)
    out = variants.vol_targeted(calm, exposure)
    assert out.iloc[:20].tolist() == pytest.approx(calm.iloc[:20].tolist(), abs=1e-3)  # scale 1 until 20 days
    assert out.iloc[-1] != calm.iloc[-1]
    capped = variants.vol_targeted(calm, pd.Series(1.0, index=index))
    assert (capped / calm).dropna().abs().max() <= 1.0 + 1e-6 + variants.COST  # exposure 1 allows no scale-up


def test_thread_parity_weights_sum_to_one_and_favour_the_quiet_thread():
    returns = agents(700)
    weights = variants.thread_parity(returns)
    assert weights.sum(axis=1).tolist() == pytest.approx([1.0] * len(weights))
    assert weights.index.min() >= pd.Timestamp("2020-06-01", tz="UTC")
    quiet = returns.assign(alpha=returns["alpha"] * 0.1, beta=returns["beta"] * 0.1)
    tilted = variants.thread_parity(quiet)
    assert tilted[["alpha", "beta"]].iloc[-1].sum() > weights[["alpha", "beta"]].iloc[-1].sum()


def test_consensus_scaling_is_capped_and_costed():
    returns = agents(500)
    held = held_for(returns).drop(columns="flat")
    null, scaled = variants.consensus_scaled(returns, held)
    assert null.equals(returns[held.columns].mean(axis=1))
    assert (scaled.abs() <= null.abs() * variants.CONSENSUS_CLIP[1] + variants.COST * 2).all()
    assert not scaled.equals(null)


def test_bagged_rule_is_long_or_flat_and_bagged_shadow_reads_both_coins(tmp_path):
    close = pd.Series(prices(400, seed=1)["close"].to_numpy())
    rule = variants.bagged_rule(close)
    assert rule.between(0.0, 1.0).all()
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(600, seed=2), [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, prices(600, seed=3), [EVENT_TIME])
    assert len(variants.bagged_shadow(store)) > 300


def judged(vol_ratio, drawdown_ok, p_better):
    return SimpleNamespace(
        vol_ratio=vol_ratio, verdict=SimpleNamespace(drawdown_ok=drawdown_ok, p_better=p_better)
    )


def test_forward_decision_applies_each_rule():
    index = pd.date_range("2021-01-01", periods=400, freq="D", tz="UTC")
    rng = np.random.default_rng(1)
    frame = pd.DataFrame(
        {
            variants.GATE: rng.normal(0.0004, 0.005, 400),
            variants.ALL: rng.normal(0.0004, 0.01, 400),
            "good": rng.normal(0.002, 0.004, 400),
            "bad": rng.normal(-0.002, 0.01, 400),
        },
        index=index,
    )
    assert variants.forward_decision("good", frame, judged(0.5, True, 0.9)).qualifies
    assert not variants.forward_decision("bad", frame, judged(1.2, False, 0.1)).qualifies
    reducer = frame.assign(bad=frame[variants.ALL] * 0.1)
    assert variants.forward_decision("bad", reducer, judged(0.5, True, 0.5)).qualifies  # a risk reducer
    gate_like = frame.assign(**{variants.DEDUP: frame["good"]})
    assert variants.forward_decision(variants.DEDUP, gate_like, judged(0.5, True, 0.5)).qualifies
    assert not variants.forward_decision(variants.DEDUP, gate_like, judged(0.95, True, 0.5)).qualifies


def test_idle_cash_adds_the_cash_return_on_unused_capital(tmp_path):
    store = Store(tmp_path / "data")
    days = pd.date_range("2021-01-01", periods=800, freq="D", tz="UTC")
    bil = pd.DataFrame(
        {
            EVENT_TIME: days,
            AVAILABLE_AT: days + pd.Timedelta(days=1),
            "symbol": "BIL",
            "adjclose": 100 * (1.0002 ** np.arange(800)),
            "close": 100 * (1.0002 ** np.arange(800)),
            "dividend": 0.0,
        }
    )
    store.write("yahoo/daily/BIL", bil, ["symbol", EVENT_TIME])
    weights = pd.DataFrame({"a": 0.5, "b": 0.5}, index=days)
    held = pd.DataFrame({"a": 0.0, "b": 0.0}, index=days)
    net = pd.Series(0.0, index=days)
    rows = variants.idle_cash_rows(store, weights, held, net)
    assert [r[1] for r in rows] == ["gate-trailing", "gate-trailing + idle cash"] * 2
    plain, boosted = rows[0], rows[1]
    assert boosted[5] > plain[5]  # the idle capital earned something


def test_the_report_runs_end_to_end(tmp_path, capsys, monkeypatch):
    returns = agents(1000)
    held = held_for(returns).drop(columns="flat")
    state = features(returns)
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(1200, seed=2), [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, prices(1200, seed=3), [EVENT_TIME])
    days = pd.date_range("2019-01-01", periods=1500, freq="D", tz="UTC")
    store.write(
        "yahoo/daily/BIL",
        pd.DataFrame(
            {
                EVENT_TIME: days,
                AVAILABLE_AT: days + pd.Timedelta(days=1),
                "symbol": "BIL",
                "adjclose": 100.0 + np.arange(1500) * 0.01,
                "close": 100.0 + np.arange(1500) * 0.01,
                "dividend": 0.0,
            }
        ),
        ["symbol", EVENT_TIME],
    )
    monkeypatch.setattr(variants, "load", lambda _s, holdout=False: (returns, state))
    monkeypatch.setattr(variants, "agent_book", lambda _s, cut=None, end=None: (returns[held.columns], held))
    out = tmp_path / "v.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "variants", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("# Swarm variants", "## Earns a forward test", "## The bagged shadow", "idle-cash yield"):
        assert heading in text
    assert variants.variants_report(store, argparse.Namespace()).startswith("# Swarm variants")


def test_thread_parity_weights_on_a_day_never_depend_on_that_day_or_later_returns():
    """Rewriting every return from day 560 on leaves the weights up to and including day 560 unchanged.

    The weights for day t come from volatility known before t (a shift of one day); a weight that moved here
    would mean a look-ahead, and one that did not move afterwards would mean the test cannot see lags at all.
    """
    returns = agents(700)
    cut = returns.index[560]
    rewritten = returns.copy()
    rng = np.random.default_rng(11)
    rewritten.loc[rewritten.index >= cut] = rng.normal(0, 0.05, rewritten.loc[rewritten.index >= cut].shape)
    first, second = variants.thread_parity(returns), variants.thread_parity(rewritten)
    before = first.index <= cut
    pd.testing.assert_frame_equal(first[before], second[before])
    assert not np.allclose(first[~before].to_numpy(), second[~before].to_numpy())
