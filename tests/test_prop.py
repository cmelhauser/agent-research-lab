"""The challenge simulator: phase logic on hand-made paths, the family, scoring and the report."""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import prop

ONE = prop.RuleSet((0.10,), 0.05, 0.10, False, (0, 0.0), None, None)


def paths(*daily):
    arr = np.array(daily, dtype=float)
    return prop.Paths(arr, arr.copy())


def test_the_family_has_192_rule_sets_with_labels():
    rules = prop.family()
    assert len(rules) == 192
    assert len({r.label for r in rules}) == 16  # phases x cap x floor x model
    assert "2-step cap 3% floor 6% trailing" in {r.label for r in rules}


def test_a_steady_climb_passes_and_a_crash_fails():
    climb = paths(*([0.01] * 20))
    out = prop.run_phase(climb, ONE, 0.10, np.array([0]))
    assert out.result.tolist() == [1]
    assert out.days[0] == 10  # 1.01**10 > 1.10 on day 10
    crash = paths(0.01, -0.06, 0.01)
    assert prop.run_phase(crash, ONE, 0.10, np.array([0])).result.tolist() == [0]  # daily cap
    slide = paths(*([-0.02] * 8))
    out = prop.run_phase(slide, ONE, 0.10, np.array([0]))
    assert out.result.tolist() == [0]
    assert out.days[0] == 6  # 0.98**6 < 0.90
    flat = paths(*([0.0] * 5))
    assert prop.run_phase(flat, ONE, 0.10, np.array([0])).result.tolist() == [-1]


def test_intraday_worst_can_breach_the_cap_when_the_close_does_not():
    p = prop.Paths(np.array([0.01, 0.0, 0.01]), np.array([0.01, -0.06, 0.01]))
    assert prop.run_phase(p, ONE, 0.10, np.array([0])).result.tolist() == [0]


def test_trailing_floor_follows_the_peak_and_static_does_not():
    up_then_down = paths(0.05, 0.04, -0.03, -0.03, -0.03)  # peak 1.092, then down to 0.997
    static = prop.run_phase(up_then_down, ONE, 0.20, np.array([0]))
    trailing = prop.run_phase(up_then_down, ONE._replace(trailing=True, floor=0.06), 0.20, np.array([0]))
    assert static.result.tolist() == [-1]
    assert trailing.result.tolist() == [0]


def test_qualifying_days_time_limit_and_consistency_gate_the_pass():
    climb = paths(0.11, 0.0, 0.0, 0.0, 0.0)  # target hit on day 1 in one jump
    assert prop.run_phase(climb, ONE, 0.10, np.array([0])).days.tolist() == [1]
    need_five = ONE._replace(qualifying=(5, 0.008))
    assert prop.run_phase(climb, need_five, 0.10, np.array([0])).result.tolist() == [-1]
    consistent = ONE._replace(consistency=0.40)
    assert prop.run_phase(climb, consistent, 0.10, np.array([0])).result.tolist() == [-1]
    slow = paths(*([0.005] * 40))
    out = prop.run_phase(slow, ONE._replace(time_limit=10), 0.10, np.array([0]))
    assert out.result.tolist() == [0]
    assert out.days[0] == 11


def test_two_phases_run_in_turn_and_add_their_days():
    two = ONE._replace(phases=(0.10, 0.05))
    climb = paths(*([0.01] * 40))
    out = prop.run_evaluation(climb, two, np.array([0, 5]))
    assert out.result.tolist() == [1, 1]
    assert out.days[0] == 10 + 5  # 1.01**5 > 1.05
    fail_late = paths(*([0.01] * 10), -0.06)
    assert prop.run_evaluation(fail_late, two, np.array([0])).result.tolist() == [0]


def test_a_funded_year_survives_only_without_a_breach_and_only_when_complete():
    calm = paths(*([0.001] * 400))
    survives, monthly = prop.funded_year(calm, ONE, np.array([0, 10]))
    assert survives.tolist() == [True, True]
    assert monthly[0] == pytest.approx(1.001**30 - 1)
    breach = paths(*([0.001] * 100), -0.07, *([0.001] * 300))
    survives, _ = prop.funded_year(breach, ONE, np.array([0]))
    assert survives.tolist() == [False]
    short = paths(*([0.001] * 100))
    survives, _ = prop.funded_year(short, ONE, np.array([0]))
    assert survives.size == 0


def test_scoring_skips_undecided_rule_sets_and_summarises_the_weak_quartile():
    rng = np.random.default_rng(1)
    noisy = paths(*rng.normal(0.002, 0.01, 3000))
    score = prop.score_rules(noisy, ONE)
    assert score is not None
    assert score.rules == ONE
    assert 0.0 <= score.p_pass <= 1.0
    assert score.decided >= prop.MIN_DECIDED
    assert prop.score_rules(paths(*([0.0] * 100)), ONE) is None
    scores = [score._replace(p_pass=p) for p in (0.2, 0.4, 0.6, 0.8)]
    summary = prop.summarise("x", 0.5, scores)
    assert summary.weak_pass == pytest.approx(0.35)
    assert summary.rule_sets == 4
    best = prop.best_by_size([summary, summary._replace(size=1.0, weak_pass=0.5)])
    assert [(b.strategy, b.size) for b in best] == []  # "x" is not a listed strategy
    listed = [
        summary._replace(strategy=prop.STRATEGIES[0]),
        summary._replace(strategy=prop.STRATEGIES[0], size=1.0, weak_pass=0.9),
    ]
    assert prop.best_by_size(listed)[0].size == 1.0


def hourly_frame(start: str, days: int, dip: float) -> pd.DataFrame:
    hours = pd.date_range(start, periods=days * 24, freq="h", tz="UTC")
    close = np.full(len(hours), 100.0)
    close[12::24] = 100.0 * (1 + dip)  # a midday dip every day, closed flat
    return pd.DataFrame({EVENT_TIME: hours, AVAILABLE_AT: hours + pd.Timedelta(hours=1), "close": close})


def test_intraday_worst_takes_the_held_share_of_the_days_lowest_point(tmp_path):
    store = Store(tmp_path / "data")
    store.write("hourly/a", hourly_frame("2024-01-01", 5, -0.04), [EVENT_TIME])
    store.write("hourly/b", hourly_frame("2024-01-01", 5, -0.02), [EVENT_TIME])
    days = pd.date_range("2024-01-02", periods=3, freq="D", tz="UTC")
    held = pd.Series([1.0, 0.5, 0.0], index=days)
    worst = prop.intraday_worst(store, {"hourly/a": 0.5, "hourly/b": 0.5}, held)
    assert worst.tolist() == pytest.approx([-0.03, -0.015, 0.0])


def test_report_end_to_end_without_hourly_data(tmp_path, capsys, monkeypatch):
    store = write_store(tmp_path)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    monkeypatch.setattr(prop, "COST_LEVELS", (("30 bps", prop.Costs(20.0, 10.0)),))
    few = prop.family()[:4]
    monkeypatch.setattr(prop, "family", lambda: few)
    monkeypatch.setattr(prop, "HOURLY", {})
    out = tmp_path / "p.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "prop", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## 30 bps per side (decision level)" in text
    assert "P(pass), weak quartile" in text
    assert prop.prop_report(store, argparse.Namespace()).startswith("# Challenge simulator")


def test_two_phases_stop_early_when_every_start_fails_phase_one():
    two = ONE._replace(phases=(0.10, 0.05))
    crash = paths(0.01, -0.06, 0.01, 0.01)
    out = prop.run_evaluation(crash, two, np.array([0, 1]))
    assert out.result.tolist() == [0, 0]


def test_strategy_paths_use_hourly_data_only_where_it_exists(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.write("hourly/btc", hourly_frame("2024-01-01", 4, -0.05), [EVENT_TIME])
    days = pd.date_range("2024-01-02", periods=5, freq="D", tz="UTC")  # the last day has no hourly bars
    returns = pd.DataFrame({name: np.full(5, 0.001) for name in prop.STRATEGIES}, index=days)
    held = {"incumbent": pd.Series(1.0, index=days)}
    monkeypatch.setattr(prop, "HOURLY", {"incumbent": {"hourly/btc": 1.0}})
    out = prop.strategy_paths(store, returns, held)
    assert out["incumbent"].worst.tolist() == pytest.approx([-0.05, -0.05, -0.05, 0.001, 0.001])
    assert out["shadow"].worst.tolist() == pytest.approx([0.001] * 5)  # no hourly data, daily only


def test_best_by_size_keeps_the_higher_weak_quartile():
    base = prop.Summary(prop.STRATEGIES[1], 0.25, 0.6, 50.0, 0.9, 0.01, 100.0, 4)
    picked = prop.best_by_size([base, base._replace(size=0.5, weak_pass=0.4)])
    assert [(p.strategy, p.size) for p in picked] == [(prop.STRATEGIES[1], 0.25)]


def test_cost_sections_without_any_decided_rule_set_give_empty_tables(tmp_path, monkeypatch):
    store = write_store(tmp_path)
    monkeypatch.setattr(prop, "score_rules", lambda *_: None)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    monkeypatch.setattr(prop, "HOURLY", {})
    btc, eth = store.read(prop.DAILY), store.read(prop.ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in prop.FILTERS.values()}
    tickers = {t for rule in prop.RULES.values() for t, _, _ in rule} | {prop.CASH}
    prices = {t: prop.load_prices(store, t) for t in tickers}
    sections = prop.cost_sections(
        store, (btc, eth, series, prices), "30 bps", prop.Costs(20.0, 10.0), prop.family()[:2]
    )
    assert sections[0].startswith("## 30 bps per side (decision level)")
    assert sections[1].count("\n") == 1  # a header row and its rule only


def test_factor_rows_group_scores_by_each_rule_feature():
    quick = prop.Score(ONE._replace(time_limit=30), 0.2, 20.0, 0.1, 0.01, 50)
    slow = prop.Score(ONE, 0.8, 100.0, math.nan, 0.01, 50)
    rows = prop.factor_rows("x", 0.5, [quick, slow])
    by_limit = {r[3]: r[4] for r in rows if r[2] == "time limit"}
    assert by_limit == {"none": 0.8, "30 days": 0.2}
    static = next(r for r in rows if r[2] == "floor model")
    assert static[3] == "static"
    assert static[4] == pytest.approx(0.5)
    assert static[5] == pytest.approx(0.1)  # the NaN survival is left out of the mean


SUB = ONE._replace(phases=(0.10,))


def test_the_sizer_shrinks_after_losses_and_caps_by_volatility():
    quiet = paths(*([0.0] * 30), -0.04, 0.02, 0.02)
    sized = prop.Layers(sizer=True)
    daily, worst = prop.layered_windows(quiet, ONE, np.array([0]), 33, sized)
    assert daily[0, 30] == pytest.approx(-0.04)  # full size before any loss (no volatility yet: cap unused)
    assert daily[0, 31] == pytest.approx(0.02 * 0.6)  # distance to the 10% floor is 6% of the initial 10%
    assert worst[0, 31] == daily[0, 31]
    wild = paths(*([0.05, -0.05] * 15))  # 20-day sigma about 5%: cap 5% / (3 x 5%) = 0.33
    daily, _ = prop.layered_windows(wild, ONE, np.array([0]), 30, sized)
    assert abs(daily[0, 29]) < 0.05 * 0.4
    plain, _ = prop.layered_windows(wild, ONE, np.array([0]), 30, prop.NONE)
    assert plain[0, 29] == pytest.approx(-0.05)


def test_the_sizer_uses_the_trailing_floor_when_the_floor_trails():
    up_then_down = paths(0.10, -0.02, 0.01)
    daily, _ = prop.layered_windows(
        up_then_down, ONE._replace(trailing=True), np.array([0]), 3, prop.Layers(sizer=True)
    )
    assert daily[0, 2] == pytest.approx(0.01 * ((1.10 * 0.98) - (1.10 - 0.10)) / 0.10)


def test_the_guard_flattens_at_sixty_percent_of_the_cap():
    p = prop.Paths(np.array([0.01, -0.01, 0.02]), np.array([0.01, -0.04, 0.02]))
    daily, worst = prop.layered_windows(p, ONE, np.array([0]), 3, prop.Layers(guard=True))
    assert daily[0, 1] == pytest.approx(-0.03 - prop.GUARD_COST)
    assert worst[0, 1] == daily[0, 1]
    assert daily[0, 2] == pytest.approx(0.02)
    out = prop.run_phase(p, ONE, 0.10, np.array([0]), prop.Layers(guard=True))
    assert out.result.tolist() == [-1]  # the cap was not breached thanks to the guard


def test_layers_keep_nan_past_the_end_of_the_data():
    short = paths(0.01, 0.01)
    daily, worst = prop.layered_windows(short, ONE, np.array([0]), 4, prop.Layers(True, True))
    assert np.isnan(daily[0, 2:]).all()
    assert np.isnan(worst[0, 2:]).all()


def test_layer_labels_and_the_decision_family():
    assert [v.label for v in prop.VARIANTS] == ["baseline", "floor-sizer", "daily-guard", "both"]
    sub = prop.decision_family()
    assert len(sub) == 32
    assert all(r.time_limit is None and not r.trailing for r in sub)


def test_layer_rows_judge_adoption_on_the_sub_family(monkeypatch):
    rng = np.random.default_rng(2)
    noisy = paths(*rng.normal(0.002, 0.015, 2500))
    rows = prop.layer_rows(prop.STRATEGIES[0], noisy, prop.family()[:3], prop.decision_family()[:3])
    assert [r.layers for r in rows] == ["baseline", "floor-sizer", "daily-guard", "both"]
    assert not rows[0].adopted
    table = prop.layer_table(rows)
    assert "decision sub-family: P(pass) weak quartile" in table
    monkeypatch.setattr(prop, "score_rules", lambda *_: None)
    assert not prop.layer_rows(prop.STRATEGIES[0], noisy, prop.family()[:1], prop.decision_family()[:1])


def test_layers_report_end_to_end(tmp_path, capsys, monkeypatch):
    store = write_store(tmp_path)
    few = prop.family()[:2] + prop.decision_family()[:2]
    monkeypatch.setattr(prop, "family", lambda: few)
    monkeypatch.setattr(prop, "COST_LEVELS", (("30 bps", prop.Costs(20.0, 10.0)),))
    monkeypatch.setattr(prop, "HOURLY", {})
    monkeypatch.setattr(prop, "STRATEGIES", prop.STRATEGIES[:2])
    out = tmp_path / "l.md"
    assert (
        lab(tmp_path, "research", "--data-dir", str(store.root), "prop-layers", "--out", str(out)) == EXIT_OK
    )
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## 30 bps per side (decision level)" in text
    assert "| adopted |" in text
    assert prop.prop_layers_report(store, argparse.Namespace()).startswith("# Prop layers")
