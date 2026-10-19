"""P6: positions per coin, weekly holding, legs and their combination, cap-aware sizing, the rule and the
report."""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store
from test_prop import with_hourly_and_funding

from lab.cli import EXIT_OK
from lab.research import p6, prop


def world(tmp_path):
    store = with_hourly_and_funding(write_store(tmp_path))
    inputs, base = p6.inputs_for(store)
    return store, inputs, base


def test_positions_per_strategy_and_coin_and_the_trio(tmp_path):
    _store, inputs, _base = world(tmp_path)
    btc, eth = inputs.bars["BTC-USD"], inputs.bars["ETH-USD"]
    assert (p6.positions("incumbent", "ETH-USD", eth, inputs.series) == 0).all()
    assert p6.positions("incumbent", "BTC-USD", btc, inputs.series).max() > 0
    shadow = p6.positions("shadow", "BTC-USD", btc, inputs.series)
    assert shadow.max() <= 0.5 + 1e-9
    dollar = p6.positions("dollar-weak", "ETH-USD", eth, inputs.series)
    assert dollar.between(0.0, 0.5 + 1e-9).all()
    trio = p6.trio_positions("BTC-USD", btc, inputs.series)
    assert trio.between(0.0, 1.0).all()


def test_weekly_holds_the_position_from_the_first_day_of_the_week():
    bars = pd.DataFrame(
        {"event_time": pd.date_range("2024-01-01", periods=10, freq="D", tz="UTC")}
    )  # a Monday
    position = pd.Series(np.arange(10, dtype=float))
    held = p6.weekly(position, bars)
    assert held.tolist() == [0, 0, 0, 0, 0, 0, 0, 7, 7, 7]


def test_legs_combine_into_one_account_and_cap_aware_scales_by_the_largest_recent_loss(tmp_path):
    _store, inputs, _base = world(tmp_path)
    legs = p6.legs_for(inputs, p6.CRYPTO)
    assert len(legs) == 2
    account = p6.combine(legs)
    assert account.daily.shape == legs[0].daily.shape
    assert account.closes.shape[1] == 24
    worst = p6.trailing_worst(account)
    assert np.isnan(worst[: p6.MIN_HISTORY]).all()
    sized = p6.cap_aware(account, 0.05)
    assert (np.abs(sized.daily) <= np.abs(account.daily) + 1e-12).all()
    assert sized.daily[: p6.MIN_HISTORY].tolist() == [0.0] * p6.MIN_HISTORY
    finite = ~np.isnan(account.lows) & ~np.isnan(worst)[:, None]
    assert (np.abs(sized.lows[finite]) <= np.abs(account.lows[finite]) + 1e-12).all()


def test_cap_aware_on_a_hand_made_path():
    daily = np.concatenate([np.zeros(70), [-0.10], np.full(5, 0.01)])
    paths = prop.Paths.from_daily(daily)
    sized = p6.cap_aware(paths, 0.05)
    assert sized.daily[71] == pytest.approx(0.01 * min(1.0, p6.K * 0.05 / 0.10))
    flat = p6.cap_aware(prop.Paths.from_daily(np.zeros(80)), 0.05)
    assert flat.daily.tolist() == [0.0] * 80  # no loss on record: no history to size on


def test_each_item_builds_paths_and_weekly_trades_less(tmp_path):
    _store, inputs, _base = world(tmp_path)
    for item in p6.ITEMS:
        paths = p6.item_paths(inputs, item, 0.05)
        assert paths.daily.shape[0] == len(inputs.index)
    daily_legs, weekly_legs = p6.legs_for(inputs, p6.CRYPTO), p6.legs_for(inputs, p6.CRYPTO, by_week=True)
    assert np.abs(np.diff(weekly_legs[0].daily)).sum() <= np.abs(np.diff(daily_legs[0].daily)).sum() * 1.5


def test_the_rule_needs_higher_survival_and_a_kept_pass_rate():
    base = prop.Summary("b", 1.0, 0.5, 0.2, 90.0, 0.4, 0.1, 0.0, 32)
    assert p6.judge("x", base._replace(weak_survive=0.6), base, "b").adopted
    assert not p6.judge("x", base._replace(weak_survive=0.3), base, "b").adopted
    assert not p6.judge("x", base._replace(weak_survive=0.6, weak_pass=0.4), base, "b").adopted
    assert p6.judge("x", base._replace(weak_survive=0.6, weak_pass=0.46), base, "b").adopted
    assert not p6.judge("x", base._replace(weak_survive=math.nan), base, "b").adopted
    assert p6.judge("x", base._replace(weak_survive=0.1), base._replace(weak_survive=math.nan), "b").adopted


def test_report_end_to_end(tmp_path, capsys, monkeypatch):
    store, _inputs, _base = world(tmp_path)
    few = prop.decision_family()[:2]
    monkeypatch.setattr(p6, "decision_family", lambda: few)
    out = tmp_path / "p6.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "p6", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## The pre-registered rule" in text
    assert "Adopted" in text or "No item is adopted" in text
    assert p6.p6_report(store, argparse.Namespace()).startswith("# P6")
