"""The corrected challenge simulator: phase logic on hand-made paths, the layers, hourly paths, scoring."""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.errors import LabError
from lab.research import prop

ONE = prop.RuleSet((0.10,), 0.05, 0.10, False, (0, 0.0), None, None)
P = prop.Paths.from_daily


def paths(*daily):
    return P(np.array(daily, dtype=float))


def test_the_family_has_192_rule_sets_and_the_decision_sub_family_32():
    rules = prop.family()
    assert len(rules) == 192
    assert len({r.label for r in rules}) == 16
    sub = prop.decision_family()
    assert len(sub) == 32
    assert all(r.time_limit is None and not r.trailing for r in sub)


def test_from_daily_and_scaling_and_windows():
    p = P([0.01, -0.02], worst=[0.0, -0.03], funding=[0.001, 0.001])
    assert p.closes.shape == (2, prop.HOURS)
    assert p.closes[1, -1] == -0.02
    assert p.lows[1, 0] == -0.03
    half = p.scaled(0.5)
    assert half.daily[1] == -0.01
    assert half.funding[0] == 0.0005
    assert half.window(np.array([False, True])).daily.tolist() == [-0.01]


def test_a_steady_climb_passes_and_a_crash_fails():
    out = prop.run_phase(paths(*([0.01] * 20)), ONE, 0.10, np.array([0]))
    assert out.result.tolist() == [1]
    assert out.days[0] == 10
    assert prop.run_phase(paths(0.01, -0.06, 0.01), ONE, 0.10, np.array([0])).result.tolist() == [0]
    out = prop.run_phase(paths(*([-0.02] * 8)), ONE, 0.10, np.array([0]))
    assert out.result.tolist() == [0]
    assert out.days[0] == 6
    assert prop.run_phase(paths(*([0.0] * 5)), ONE, 0.10, np.array([0])).result.tolist() == [-1]


def test_cap_and_floor_are_tested_on_the_lows_against_the_phase_start():
    dip = P([0.01, 0.0, 0.01], worst=[0.01, -0.06, 0.01])
    assert prop.run_phase(dip, ONE, 0.10, np.array([0])).result.tolist() == [0]
    # Ahead by 12%, a 5.5% loss is allowed on current equity but not against the starting balance.
    ahead = P([0.12, -0.055, 0.0])
    assert prop.run_phase(ahead, ONE, 0.20, np.array([0])).result.tolist() == [0]
    floor_dip = P([0.0, -0.05, 0.0], worst=[0.0, -0.11, 0.0])
    assert prop.run_phase(floor_dip, ONE, 0.10, np.array([0])).result.tolist() == [0]


def test_trailing_floor_follows_the_peak_and_static_does_not():
    up_then_down = paths(0.05, 0.04, -0.03, -0.03, -0.03)
    assert prop.run_phase(up_then_down, ONE, 0.20, np.array([0])).result.tolist() == [-1]
    trailing = ONE._replace(trailing=True, floor=0.06)
    assert prop.run_phase(up_then_down, trailing, 0.20, np.array([0])).result.tolist() == [0]


def test_qualifying_days_time_limit_and_consistency_gate_the_pass():
    climb = paths(0.11, 0.0, 0.0, 0.0, 0.0)
    assert prop.run_phase(climb, ONE, 0.10, np.array([0])).days.tolist() == [1]
    need_five = ONE._replace(qualifying=(5, 0.008))
    assert prop.run_phase(climb, need_five, 0.10, np.array([0])).result.tolist() == [-1]
    assert prop.run_phase(climb, ONE._replace(consistency=0.40), 0.10, np.array([0])).result.tolist() == [-1]
    out = prop.run_phase(paths(*([0.005] * 40)), ONE._replace(time_limit=10), 0.10, np.array([0]))
    assert out.result.tolist() == [0]
    assert out.days[0] == 11


def test_two_phases_run_in_turn_and_stop_when_every_start_fails():
    two = ONE._replace(phases=(0.10, 0.05))
    out = prop.run_evaluation(paths(*([0.01] * 40)), two, np.array([0, 5]))
    assert out.result.tolist() == [1, 1]
    assert out.days[0] == 15
    assert prop.run_evaluation(paths(*([0.01] * 10), -0.06), two, np.array([0])).result.tolist() == [0]
    assert prop.run_evaluation(paths(0.01, -0.06, 0.01, 0.01), two, np.array([0, 1])).result.tolist() == [
        0,
        0,
    ]


def test_funding_is_charged_in_the_pass_path():
    free = prop.run_phase(paths(*([0.01] * 20)), ONE, 0.10, np.array([0]))
    paid = prop.run_phase(P(np.full(20, 0.01), funding=np.full(20, 0.004)), ONE, 0.10, np.array([0]))
    assert paid.days[0] > free.days[0]


def test_a_funded_year_pays_out_monthly_and_survives_only_without_a_breach():
    calm = paths(*([0.001] * 400))
    survives, paid = prop.funded_year(calm, ONE, np.array([0, 10]))
    assert survives.tolist() == [True, True]
    assert paid[0] == pytest.approx(12 * (1.001**30 - 1))
    capped = ONE._replace(payout_cap=0.01)
    assert prop.funded_year(calm, capped, np.array([0]))[1][0] == pytest.approx(0.12)
    breach = paths(*([0.001] * 100), -0.07, *([0.001] * 300))
    assert prop.funded_year(breach, ONE, np.array([0]))[0].tolist() == [False]
    assert prop.funded_year(paths(*([0.001] * 100)), ONE, np.array([0]))[0].size == 0


def test_a_breached_account_stops_paying_out():
    # +0.1% a day for 100 days, a -7% day (past the 5% daily cap), then +0.5% a day for the rest of the year.
    dead = paths(*([0.001] * 100), -0.07, *([0.005] * 299))
    survives, paid = prop.funded_year(dead, ONE, np.array([0]))
    assert survives.tolist() == [False]
    assert paid[0] == pytest.approx(
        3 * (1.001**30 - 1)
    )  # only the three monthly payouts taken before the breach
    assert paid[0] < 0.15  # not the 1.4 of the balance a dead account used to pay out after the breach


def test_the_days_close_is_one_of_the_tested_points():
    # The hourly lows never go below -2%, but the day closes 6% down (a loss with no hourly low).
    p = P([-0.06], worst=[-0.02], per_side=0.001)
    out = prop.simulate(p, ONE, np.array([0]), prop.NONE)[0]
    assert out.breach[0, 0]  # past the 5% daily cap on the close


def test_the_press_enlarges_the_position_only_after_the_cushion_is_reached():
    pressed = prop.Layers(press=0.5, press_after=0.02)
    out = prop.simulate(paths(0.03, 0.01, 0.01), ONE, np.array([0]), pressed)[0]
    assert out.returns[0, 0] == pytest.approx(0.03)  # equity starts at 1.0: not yet ahead by 2%
    assert out.returns[0, 1] == pytest.approx(0.015)  # equity 1.03 is past the cushion: 1.5x
    assert prop.Layers(press=0.5).label == "press +50% after 2%"
    assert "press" in prop.Layers(True, True, press=0.5).label
    plain = prop.simulate(paths(0.03, 0.01, 0.01), ONE, np.array([0]), prop.NONE)[0]
    assert plain.returns[0, 1] == pytest.approx(0.01)


def test_the_guard_fills_at_the_hourly_close_or_at_the_trigger():
    p = P([0.01, -0.01, 0.02], worst=[0.01, -0.04, 0.02], per_side=0.001)
    hourly = prop.simulate(p, ONE, np.array([0]), prop.Layers(guard=True))[0]
    assert hourly.returns[0, 1] == pytest.approx(-0.04 - 0.002)  # the next hourly close after the cross
    assert not hourly.breach[0, 1]
    stop = prop.simulate(p, ONE, np.array([0]), prop.Layers(guard=True, stop=True))[0]
    assert stop.returns[0, 1] == pytest.approx(-0.03 / 1.01 - 0.002)  # a resting stop at 60% of the cap
    assert hourly.returns[0, 2] == pytest.approx(0.02)
    plain = prop.simulate(p, ONE, np.array([0]), prop.NONE)[0]
    assert plain.returns[0, 1] == pytest.approx(-0.01)


def test_the_sizer_shrinks_after_losses_and_caps_by_volatility():
    quiet = paths(*([0.0] * 30), -0.04, 0.02, 0.02)
    sized = prop.simulate(quiet, ONE, np.array([0]), prop.Layers(sizer=True))[0]
    assert sized.returns[0, 30] == pytest.approx(-0.04)
    assert sized.returns[0, 31] == pytest.approx(0.02 * 0.6)  # 6% of the initial 10% distance remains
    wild = paths(*([0.05, -0.05] * 15))
    sized = prop.simulate(wild, ONE, np.array([0]), prop.Layers(sizer=True))[0]
    assert abs(sized.returns[0, 29]) < 0.05 * 0.4
    trailing = ONE._replace(trailing=True)
    sized = prop.simulate(paths(0.10, -0.02, 0.01), trailing, np.array([0]), prop.Layers(sizer=True))[0]
    assert sized.returns[0, 2] == pytest.approx(0.01 * ((1.10 * 0.98) - (1.10 - 0.10)) / 0.10)


def test_layers_keep_nan_past_the_end_of_the_data():
    out = prop.simulate(paths(0.01, 0.01), ONE, np.array([0]), prop.Layers(True, True))[0]
    assert np.isnan(out.returns[0, 2:]).all()
    assert not out.known[0, 2:].any()


def test_layer_labels():
    assert [v.label for v in prop.VARIANTS] == [
        "baseline",
        "floor-sizer",
        "daily-guard (hourly fill)",
        "floor-sizer + daily-guard (hourly fill)",
        "floor-sizer + daily-guard (stop fill)",
    ]


def test_scoring_counts_all_full_window_starts_and_the_stuck_share():
    rng = np.random.default_rng(1)
    noisy = paths(*rng.normal(0.002, 0.01, 3000))
    score = prop.score_rules(noisy, ONE)
    assert score is not None
    assert score.rules == ONE
    assert 0.0 <= score.p_pass <= 1.0
    assert 0.0 <= score.stuck <= 1.0
    assert score.p_pass + score.stuck <= 1.0 + 1e-9
    assert score.starts >= prop.MIN_STARTS
    assert prop.score_rules(paths(*([0.0] * 100)), ONE) is None
    flat = prop.score_rules(paths(*([0.0] * 800)), ONE)
    assert flat.stuck == 1.0
    assert flat.p_pass == 0.0
    assert math.isnan(flat.median_days)
    scores = [score._replace(p_pass=p, stuck=s) for p, s in ((0.2, 0.5), (0.4, 0.4), (0.6, 0.3), (0.8, 0.2))]
    summary = prop.summarise("x", 0.5, scores)
    assert summary.weak_pass == pytest.approx(0.35)
    assert summary.weak_stuck == pytest.approx(0.425)
    assert summary.rule_sets == 4
    assert math.isnan(prop.quantile([math.nan], 50))


def test_best_by_size_prefers_the_smaller_size_on_ties():
    base = prop.Summary(prop.STRATEGIES[1], 0.25, 0.6, 0.1, 50.0, 0.9, 0.1, 100.0, 4)
    picked = prop.best_by_size([base._replace(size=0.5), base])
    assert [(p.strategy, p.size) for p in picked] == [(prop.STRATEGIES[1], 0.25)]
    assert prop.best_by_size([base, base._replace(size=1.0, weak_pass=0.9)])[0].size == 1.0


def hourly_frame(start: str, days: int, dip: float) -> pd.DataFrame:
    hours = pd.date_range(start, periods=days * 24, freq="h", tz="UTC")
    close = np.full(len(hours), 100.0)
    low = close.copy()
    low[12::24] = 100.0 * (1 + dip)  # a midday wick every day, closed flat
    return pd.DataFrame(
        {
            EVENT_TIME: hours,
            AVAILABLE_AT: hours + pd.Timedelta(hours=1),
            "close": close,
            "low": low,
            "high": close,
        }
    )


def funding_frame(start: str, days: int, rate: float) -> pd.DataFrame:
    times = pd.date_range(start, periods=days * 3, freq="8h", tz="UTC")
    return pd.DataFrame({EVENT_TIME: times, AVAILABLE_AT: times, "funding_rate": rate})


def test_hourly_matrix_and_daily_funding(tmp_path):
    store = Store(tmp_path / "data")
    store.write("hourly/x", hourly_frame("2024-01-01", 3, -0.04), [EVENT_TIME])
    closes, lows = prop.hourly_matrix(store, "hourly/x")
    assert closes.shape[1] == prop.HOURS
    assert lows.iloc[1, 12] == pytest.approx(-0.04)
    assert closes.iloc[1, 12] == pytest.approx(0.0)
    store.write("funding/x", funding_frame("2024-01-01", 2, 0.0001), [EVENT_TIME])
    assert prop.daily_funding(store, "funding/x").iloc[0] == pytest.approx(0.0003)


def with_hourly_and_funding(store: Store, days=1400):
    for dataset in prop.HOURLY_BARS.values():
        store.write(dataset, hourly_frame("2018-06-01", days, -0.03), [EVENT_TIME])
    for dataset in prop.FUNDING.values():
        store.write(dataset, funding_frame("2018-06-01", days, 0.0001), [EVENT_TIME])
    return store


def test_strategy_paths_combine_the_coins_by_held_weight_and_refuse_closes_only(tmp_path):
    store = with_hourly_and_funding(write_store(tmp_path))
    inputs = prop.load_inputs(store)
    paths = prop.strategy_paths(store, inputs, prop.Costs(20.0, 10.0))
    assert set(paths) == set(prop.STRATEGIES)
    hold = paths[prop.HOLD[0]]
    with_data = ~np.isnan(hold.lows).all(axis=1)
    assert with_data.any()
    assert np.nanmin(hold.lows[with_data]) == pytest.approx(-0.03)  # full BTC: the wick in full
    assert (hold.funding[with_data] >= 0).all()
    trio = paths[prop.CRYPTO]
    assert np.nanmin(trio.lows[with_data]) >= -0.03  # a fraction of capital, a fraction of the wick
    assert trio.per_side == pytest.approx(0.003)
    bare = prop.Paths(
        hold.daily, np.full_like(hold.lows, np.nan), np.full_like(hold.lows, np.nan), hold.funding
    )
    with pytest.raises(LabError, match="no hourly path"):
        prop.check_paths(bare, "x")
    prop.check_paths(hold, "hold")


def test_factor_rows_group_scores_by_each_rule_feature():
    quick = prop.Score(ONE._replace(time_limit=30), 0.2, 0.1, 0.2, 20.0, 0.1, 0.05, 50)
    slow = prop.Score(ONE, 0.8, 0.0, 0.8, 100.0, math.nan, 0.1, 50)
    rows = prop.factor_rows("x", 0.5, [quick, slow])
    by_limit = {r[3]: r[4] for r in rows if r[2] == "time limit"}
    assert by_limit == {"none": 0.8, "30 days": 0.2}
    static = next(r for r in rows if r[2] == "floor model")
    assert static[3] == "static"
    assert static[5] == pytest.approx(0.1)


def test_adoption_rule_uses_the_hourly_fill_only():
    base = prop.Summary("x", 0.75, 0.5, 0.2, 90.0, 0.4, 0.1, 0.0, 32)
    better = base._replace(weak_survive=0.6)
    assert prop.adopted(prop.Layers(True, True), base, better)
    assert not prop.adopted(prop.Layers(True, True, True), base, better)
    assert not prop.adopted(prop.NONE, base, better)
    assert not prop.adopted(prop.Layers(True, True), base, better._replace(weak_pass=0.4))
    assert not prop.adopted(prop.Layers(True, True), base, better._replace(weak_survive=math.nan))
    assert prop.adopted(prop.Layers(True, True), base._replace(weak_survive=math.nan), better)


def test_layer_rows_and_table():
    rng = np.random.default_rng(2)
    noisy = paths(*rng.normal(0.002, 0.012, 2000))
    rows = prop.layer_rows(prop.STRATEGIES[0], noisy, prop.family()[:2], prop.decision_family()[:2])
    assert [r.layers for r in rows] == [v.label for v in prop.VARIANTS]
    assert not rows[0].adopted
    assert "sub-family: stuck share" in prop.layer_table(rows)


def test_reports_end_to_end(tmp_path, capsys, monkeypatch):
    store = with_hourly_and_funding(write_store(tmp_path))
    few = prop.family()[:2] + prop.decision_family()[:2]
    monkeypatch.setattr(prop, "family", lambda: few)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    monkeypatch.setattr(prop, "COST_LEVELS", (("30 bps", prop.Costs(20.0, 10.0)),))
    monkeypatch.setattr(prop, "STRATEGIES", prop.STRATEGIES[:2])
    out = tmp_path / "p.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "prop", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## 30 bps per side (decision level)" in text
    assert "stuck share, worse quartile" in text
    assert prop.prop_report(store, argparse.Namespace()).startswith("# Challenge simulator")
    out2 = tmp_path / "l.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "prop-layers", "--out", str(out2))
    assert code == EXIT_OK
    capsys.readouterr()
    assert "| adopted |" in out2.read_text(encoding="utf-8")


def test_sections_and_layer_rows_skip_strategies_with_no_decided_cells(tmp_path, monkeypatch):
    store = with_hourly_and_funding(write_store(tmp_path))
    inputs = prop.load_inputs(store)
    monkeypatch.setattr(prop, "score_rules", lambda *_: None)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    sections = prop.cost_sections(store, inputs, "30 bps", prop.Costs(20.0, 10.0), prop.family()[:1])
    assert sections[1].count("\n") == 1  # a header and its rule, no rows
    assert not prop.layer_rows(
        prop.STRATEGIES[0], P(np.zeros(800)), prop.family()[:1], prop.decision_family()[:1]
    )
