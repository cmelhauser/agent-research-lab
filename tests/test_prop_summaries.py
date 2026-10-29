"""Boundaries of the prop simulator's summaries and path builders, each checked by arithmetic.

Companion to test_prop_boundaries.py (the simulator's core) for the mutation review of the rest of prop.py:
quantiles over finite values only, the value-per-attempt formula, window padding, the family's shape, the
hourly matrix relative to the previous day's close, funding summed per day, baskets weighted and NaN where
no coin has bars, the size tie rule, the factor grouping and the adoption rule's exact margins.
"""

import argparse
import math

import numpy as np
import pandas as pd
import pytest
from test_diversifiers import write_store
from test_prop import with_hourly_and_funding

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.errors import LabError
from lab.research import prop
from lab.research.classical import rules
from lab.research.hypothetical import account_returns

RULE = prop.decision_family()[0]


def score(**changes) -> prop.Score:
    base = prop.Score(RULE, 0.5, 0.1, 0.6, 100.0, 0.8, 0.05, 40)
    return base._replace(**changes)


def test_quantile_ignores_nan_and_is_nan_without_finite_values():
    assert prop.quantile([1.0, math.nan, 3.0], 50) == 2.0
    assert prop.quantile([4.0, 1.0, 2.0, 3.0], 25) == 1.75  # numpy's linear percentile
    assert math.isnan(prop.quantile([math.nan], 50))
    assert math.isnan(prop.quantile([], 75))


def test_summarise_takes_the_weak_quartiles_and_prices_the_attempt():
    scores = [
        score(p_pass=0.2, stuck=0.4, median_days=80.0, p_survive=0.5, income=0.10),
        score(p_pass=0.4, stuck=0.2, median_days=120.0, p_survive=0.7, income=0.20),
        score(p_pass=0.6, stuck=0.1, median_days=160.0, p_survive=0.9, income=math.nan),
    ]
    s = prop.summarise("x", 0.5, scores)
    assert s.strategy == "x"
    assert s.size == 0.5
    assert s.rule_sets == 3
    assert s.weak_pass == pytest.approx(np.percentile([0.2, 0.4, 0.6], 25))
    assert s.weak_stuck == pytest.approx(np.percentile([0.4, 0.2, 0.1], 75))
    assert s.median_days == 120.0
    assert s.weak_survive == pytest.approx(np.percentile([0.5, 0.7, 0.9], 25))
    assert s.income == pytest.approx(0.15)  # the NaN income is left out of the median
    per_start = np.percentile([0.2 * 0.10, 0.4 * 0.20], 25)  # pass x income per cell, then the weak quartile
    assert s.expected_value == pytest.approx(per_start * prop.ACCOUNT * prop.SPLIT - prop.FEE)
    nothing = prop.summarise("y", 1.0, [score(income=math.nan)])
    assert nothing.expected_value == -prop.FEE  # no priced cell: the fee is lost


def test_windows_pad_with_nan_past_the_end_and_keep_the_offset():
    values = np.arange(5, dtype=float)
    out = prop.windows(values, np.array([0, 3]), 3)
    assert out.tolist()[0] == [0.0, 1.0, 2.0]
    assert out[1, 0] == 3.0
    assert out[1, 1] == 4.0
    assert np.isnan(out[1, 2])
    matrix = prop.windows(np.arange(6, dtype=float).reshape(3, 2), np.array([2]), 2)
    assert matrix.shape == (1, 2, 2)
    assert np.isnan(matrix[0, 1]).all()


def test_the_family_is_the_product_the_pre_registration_lists():
    fam = prop.family()
    assert len(fam) == 2 * 2 * 2 * 2 * 2 * 3 * 2
    assert {r.cap for r in fam} == {0.03, 0.05}
    assert {r.floor for r in fam} == {0.06, 0.10}
    assert {r.phases for r in fam} == {(0.10,), (0.10, 0.05)}
    assert {r.qualifying for r in fam} == {(0, 0.0), (5, 0.008)}
    assert {r.time_limit for r in fam} == {None, 30, 60}
    assert {r.consistency for r in fam} == {None, 0.40}
    assert all(r.payout_cap is None for r in fam)
    sub = prop.decision_family()
    assert len(sub) == 32
    assert all(r.time_limit is None and not r.trailing for r in sub)
    assert RULE.label == "1-step cap 3% floor 6% static"
    assert fam[-1].label.endswith("trailing")


def hourly_bars(days: int, start: str = "2024-01-01") -> pd.DataFrame:
    stamp = utc(pd.date_range(start, periods=days * 24, freq="h", tz="UTC"))
    close = 100.0 + np.arange(days * 24, dtype=float)  # climbs one per hour
    return pd.DataFrame(
        {EVENT_TIME: stamp, AVAILABLE_AT: stamp, "close": close, "low": close - 0.5, "high": close + 0.5}
    )


def test_the_hourly_matrix_is_relative_to_the_previous_days_last_close(tmp_path):
    store = Store(tmp_path / "data")
    bars = hourly_bars(3).drop(index=[30])  # day two is missing its 06:00 bar
    store.write("x/1h", bars, [EVENT_TIME])
    closes, lows = prop.hourly_matrix(store, "x/1h")
    assert closes.shape == (2, 24)  # the first day has no previous close and drops out of the pivot
    assert list(closes.columns) == list(range(24))
    assert closes.index[0] == pd.Timestamp("2024-01-02", tz="UTC")
    previous = 100.0 + 23  # day one's last close
    assert closes.iloc[0, 0] == pytest.approx((100.0 + 24) / previous - 1.0)
    assert lows.iloc[0, 0] == pytest.approx((100.0 + 24 - 0.5) / previous - 1.0)
    assert np.isnan(closes.iloc[0, 6])  # the missing hour stays a gap
    assert closes.iloc[0, 23] == pytest.approx((100.0 + 47) / previous - 1.0)
    assert closes.iloc[1, 0] == pytest.approx((100.0 + 48) / (100.0 + 47) - 1.0)


def test_daily_funding_sums_the_days_settlements(tmp_path):
    store = Store(tmp_path / "data")
    stamp = utc(
        pd.to_datetime(
            ["2024-01-01 00:00", "2024-01-01 08:00", "2024-01-01 16:00", "2024-01-02 00:00"], utc=True
        )
    )
    frame = pd.DataFrame(
        {EVENT_TIME: stamp, AVAILABLE_AT: stamp, "funding_rate": [0.0001, 0.0002, -0.0001, 0.0005]}
    )
    store.write("f", frame.iloc[::-1], [EVENT_TIME])  # written out of order
    daily = prop.daily_funding(store, "f")
    assert daily.tolist() == pytest.approx([0.0002, 0.0005])
    assert daily.index[0] == pd.Timestamp("2024-01-01", tz="UTC")


def test_a_basket_weights_each_coin_and_is_nan_only_where_no_coin_has_bars():
    index = pd.DatetimeIndex(pd.date_range("2024-01-01", periods=3, tz="UTC"))
    a_close = pd.DataFrame(np.full((3, 24), 0.01), index=index)
    a_close.iloc[2] = np.nan
    b_close = pd.DataFrame(np.full((3, 24), 0.03), index=index)
    b_close.iloc[1:] = np.nan
    hourly = {"A": (a_close, a_close - 0.005), "B": (b_close, b_close - 0.01)}
    funding = {"A": np.array([0.001, 0.001, 0.001]), "B": np.array([0.002, 0.002, 0.002])}
    held = {"A": pd.Series(0.5, index=index), "B": pd.Series(0.25, index=index)}
    closes, lows, fund = prop.basket(held, index, hourly, funding)
    assert closes[0, 0] == pytest.approx(0.5 * 0.01 + 0.25 * 0.03)
    assert lows[0, 0] == pytest.approx(0.5 * 0.005 + 0.25 * 0.02)
    assert closes[1, 0] == pytest.approx(0.5 * 0.01)  # B has no bars that day: it contributes zero, not NaN
    assert np.isnan(closes[2]).all()
    assert np.isnan(lows[2]).all()
    assert fund.tolist() == pytest.approx([0.5 * 0.001 + 0.25 * 0.002] * 3)
    missing = {"A": pd.Series(1.0, index=index[:1])}  # a weight series shorter than the index counts as zero
    closes, _, _ = prop.basket(missing, index, hourly, funding)
    assert closes[1, 0] == 0.0


def summary(strategy: str, size: float, weak_pass: float, weak_survive: float = 0.5) -> prop.Summary:
    return prop.Summary(strategy, size, weak_pass, 0.1, 90.0, weak_survive, 0.05, 0.0, 32)


def test_best_by_size_keeps_the_smaller_size_on_a_tie_and_the_strategy_order():
    picked = prop.best_by_size(
        [
            summary("shadow", 1.0, 0.3),
            summary("shadow", 0.5, 0.3),
            summary("incumbent", 0.25, 0.1),
            summary("incumbent", 0.75, 0.2),
        ]
    )
    assert [(s.strategy, s.size) for s in picked] == [("incumbent", 0.75), ("shadow", 0.5)]


def test_factor_rows_group_by_each_feature_and_name_the_time_limit():
    sub = prop.decision_family()
    scores = [
        score(p_pass=0.1 * i, p_survive=math.nan if i % 2 else 0.5)._replace(rules=r)
        for i, r in enumerate(sub[:4])
    ]
    rows = prop.factor_rows("s", 0.5, scores)
    labels = {(r[2], r[3]) for r in rows}
    assert ("time limit", "none") in labels
    assert ("floor model", "static") in labels
    assert {r[2] for r in rows} == {"time limit", "floor model", "daily cap", "floor"}
    cap_rows = [r for r in rows if r[2] == "daily cap"]
    for row in cap_rows:
        group = [s for s in scores if str(s.rules.cap) == row[3]]
        assert row[4] == pytest.approx(np.mean([s.p_pass for s in group]))
    survive = [r[5] for r in rows if r[2] == "time limit"]
    assert survive == [pytest.approx(0.5)]  # the NaN survivals are left out of the mean


def test_the_adoption_rule_needs_higher_survival_and_a_pass_at_most_two_points_lower():
    base = summary("s", 0.75, 0.30, 0.50)
    good = summary("s", 0.75, 0.28, 0.51)
    assert prop.adopted(prop.BOTH, base, good)
    assert not prop.adopted(prop.BOTH, base, good._replace(weak_pass=0.2799))
    assert not prop.adopted(prop.BOTH, base, good._replace(weak_survive=0.50))  # equal survival is not higher
    assert not prop.adopted(prop.NONE, base, good)
    assert not prop.adopted(prop.Layers(True, True, True), base, good)  # the optimistic fill never decides
    assert not prop.adopted(prop.BOTH, base, good._replace(weak_survive=math.nan))
    assert prop.adopted(prop.BOTH, base._replace(weak_survive=math.nan), good)


def test_check_paths_refuses_a_strategy_with_no_hourly_path_at_all():
    paths = prop.Paths.from_daily([0.01, -0.01])
    prop.check_paths(paths, "ok")
    empty = paths._replace(lows=np.full_like(paths.lows, np.nan))
    with pytest.raises(LabError, match="no hourly path"):
        prop.check_paths(empty, "bad")


def test_score_rules_needs_twenty_full_year_starts_and_counts_passes_within_the_year():
    short = prop.Paths.from_daily(np.full(prop.YEAR + prop.EVERY * (prop.MIN_STARTS - 1), 0.0))
    assert prop.score_rules(short, RULE) is None
    long_enough = prop.Paths.from_daily(np.full(prop.YEAR + prop.EVERY * prop.MIN_STARTS, 0.001))
    s = prop.score_rules(long_enough, RULE)
    assert s is not None
    assert s.starts == prop.MIN_STARTS
    assert s.p_pass == 1.0  # a steady climb of 0.1% a day passes a 10% target well inside a year
    assert s.stuck == 0.0
    assert s.p_pass_decided == 1.0
    assert 0 < s.median_days < prop.YEAR
    assert s.p_survive == 1.0
    assert s.income > 0
    flat = prop.score_rules(prop.Paths.from_daily(np.zeros(prop.YEAR + prop.EVERY * prop.MIN_STARTS)), RULE)
    assert flat.p_pass == 0.0
    assert flat.stuck == 1.0  # never passes, never breaches: every start is stuck
    assert math.isnan(flat.p_pass_decided)
    assert math.isnan(flat.median_days)
    assert math.isnan(flat.p_survive)
    assert math.isnan(flat.income)


def mixed_paths() -> prop.Paths:
    """A climb that passes, a crash that fails, then a flat stretch that is stuck: 1,000 days."""
    daily = np.concatenate([np.full(300, 0.002), np.full(40, -0.02), np.zeros(660)])
    return prop.Paths.from_daily(daily)


def test_score_rules_splits_the_starts_into_passed_failed_and_stuck_by_arithmetic():
    paths = mixed_paths()
    s = prop.score_rules(paths, RULE)
    assert s.starts == 46  # starts 0, 14, ..., 634: every start with a full year of data
    # The start day's own return is day 1, and (1.002)^48 is the first power above 1.10, so a start passes
    # on its 48th day if that day comes before the crash at index 300: starts 0..252 (19) pass, starts
    # 266..336 (6) meet the crash and breach the 6% floor, starts 350..630 (21) sit on zeros and are stuck.
    assert s.p_pass == pytest.approx(19 / 46)
    assert s.stuck == pytest.approx(21 / 46)
    assert s.p_pass_decided == pytest.approx(19 / 25)
    assert s.median_days == 48.0
    assert s.p_survive == 0.0  # every funded year, from day 48 to 300, runs into the crash and breaches
    assert s.income > 0  # but the passed accounts were paid before it
    guarded = prop.score_rules(paths, RULE, prop.BOTH)
    assert guarded.p_pass == s.p_pass  # the sizer does not change who reaches the target here
    assert guarded.stuck > s.stuck  # the daily guard flattens the crash before the floor: no failures
    assert guarded.p_survive == 1.0  # and the funded accounts survive it the same way


def test_a_pass_on_the_last_day_of_the_year_counts_and_a_day_later_does_not():
    # 730 days gives starts 0, 14, ..., 364 (27 of them); a single +10% day at index 364 is day 365 for the
    # start at 0 and inside the year for every later start, so all 27 pass; moved to index 365 it is day
    # 366 for the start at 0, which then does not pass within the year.
    daily = np.zeros(2 * prop.YEAR)
    daily[364] = 0.10
    on_time = prop.score_rules(prop.Paths.from_daily(daily), RULE)
    assert on_time.starts == 27
    assert on_time.p_pass == 1.0
    late = np.zeros(2 * prop.YEAR)
    late[365] = 0.10
    one_late = prop.score_rules(prop.Paths.from_daily(late), RULE)
    assert one_late.p_pass == pytest.approx(26 / 27)
    assert one_late.stuck == pytest.approx(1 / 27)


def test_a_fail_on_the_last_day_of_the_year_counts_as_decided():
    crash = np.zeros(2 * prop.YEAR)
    crash[364] = -0.10  # day 365 for the start at 0: through the 6% floor
    s = prop.score_rules(prop.Paths.from_daily(crash), RULE)
    assert s.p_pass == 0.0
    assert s.stuck == 0.0  # every start, the first included, is decided within its year
    assert s.p_pass_decided == 0.0


def test_factor_rows_name_a_trailing_floor():
    trailing = next(r for r in prop.family() if r.trailing)
    rows = prop.factor_rows("s", 0.5, [score()._replace(rules=trailing), score()])
    assert {r[3] for r in rows if r[2] == "floor model"} == {"trailing", "static"}


def test_the_adoption_margin_is_inclusive():
    assert 1.0 - 0.02 == 0.98  # the margin lands on an exact float
    base, candidate = summary("s", 0.75, 1.0, 0.5), summary("s", 0.75, 0.98, 0.6)
    assert prop.adopted(prop.BOTH, base, candidate)


def world(tmp_path):

    store = with_hourly_and_funding(write_store(tmp_path))
    return store, prop.load_inputs(store)


def test_coin_held_follows_the_rules_and_averages_the_trio(tmp_path):

    _store, (btc, eth, series, _prices) = world(tmp_path)
    costs = prop.Costs(20.0, 10.0)
    held = prop.coin_held(btc, eth, series, costs)
    bars = btc.sort_values("event_time").reset_index(drop=True)
    expected = rules(bars["close"])[prop.INCUMBENT].shift(1).fillna(0.0).to_numpy()
    incumbent = held["incumbent"]["BTC-USD"]
    assert incumbent.to_numpy() == pytest.approx(expected)
    assert incumbent.iloc[0] == 0.0  # nothing is held before the first decision
    assert "ETH-USD" not in held["incumbent"]
    assert (held["shadow"]["BTC-USD"] <= 0.5 + 1e-12).all()
    assert (held["dollar-weak"]["ETH-USD"] <= 0.5 + 1e-12).all()
    for coin in prop.COINS:
        parts = [held[name].get(coin) for name in ("incumbent", "shadow", "dollar-weak")]
        total = sum(p.reindex(incumbent.index).fillna(0.0) for p in parts if p is not None) / 3
        assert held[prop.CRYPTO][coin].to_numpy() == pytest.approx(total.to_numpy())
        assert not held[prop.CRYPTO][coin].isna().any()
    assert held[prop.CRYPTO]["BTC-USD"].abs().sum() > 0
    assert (held[prop.HOLD[0]]["BTC-USD"] == 1.0).all()


def test_strategy_paths_use_the_given_costs_and_start_on_the_first_day(tmp_path):

    store, inputs = world(tmp_path)
    costs = prop.Costs(20.0, 10.0)
    paths = prop.strategy_paths(store, inputs, costs)
    btc, eth, series, prices = inputs
    returns = account_returns(btc, eth, series, prices, costs)
    returns = returns[returns.index >= prop.START]
    assert returns.index[0] == prop.START  # the start day itself is kept
    assert paths[prop.CRYPTO].daily == pytest.approx(returns[prop.CRYPTO].to_numpy())
    cheaper = prop.strategy_paths(store, inputs, prop.Costs(0.0, 0.0))
    assert cheaper[prop.CRYPTO].daily.sum() > paths[prop.CRYPTO].daily.sum()
    for name in prop.STRATEGIES:  # funding is zero where no settlement is recorded, never missing or a unit
        assert not np.isnan(paths[name].funding).any()
        assert np.abs(paths[name].funding).max() < 0.01


def test_the_hourly_matrix_always_has_twenty_four_columns(tmp_path):
    store = Store(tmp_path / "data")
    bars = hourly_bars(3)
    bars = bars[bars[EVENT_TIME].dt.hour != 23]  # no 23:00 bar on any day
    store.write("x/1h", bars, [EVENT_TIME])
    closes, lows = prop.hourly_matrix(store, "x/1h")
    assert closes.shape[1] == prop.HOURS
    assert lows.shape[1] == prop.HOURS
    assert np.isnan(closes[23]).all()


def test_layer_rows_carry_the_summaries_of_each_layer_set():
    paths = mixed_paths()
    whole, sub = prop.family()[:2], prop.decision_family()[:2]
    size = prop.PICKED["incumbent"]

    def summaries(layers):
        on_whole = [s for s in (prop.score_rules(paths, r, layers) for r in whole) if s]
        on_sub = [s for s in (prop.score_rules(paths, r, layers) for r in sub) if s]
        return prop.summarise("incumbent", size, on_whole), prop.summarise("incumbent", size, on_sub)

    rows = prop.layer_rows("incumbent", paths, whole, sub)
    assert len(rows) == len(prop.VARIANTS)
    base_sub = summaries(prop.NONE)[1]
    for row, layers in zip(rows, prop.VARIANTS, strict=True):
        w, s = summaries(layers)
        assert row.strategy == "incumbent"
        assert row.layers == layers.label
        assert row.whole_pass == w.weak_pass
        assert row.whole_survive == w.weak_survive
        assert row.sub_pass == s.weak_pass
        assert row.sub_stuck == s.weak_stuck
        assert row.sub_survive == s.weak_survive
        assert row.sub_days == s.median_days
        assert row.adopted is prop.adopted(layers, base_sub, s)


def test_cost_sections_name_every_strategy_and_mark_only_the_decision_level(tmp_path, monkeypatch):
    store, inputs = world(tmp_path)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    monkeypatch.setattr(prop, "STRATEGIES", prop.STRATEGIES[:2])
    rules_ = prop.decision_family()[:1]
    decision = prop.cost_sections(store, inputs, prop.DECISION_COSTS, prop.Costs(20.0, 10.0), rules_)
    assert decision[0].startswith("## 30 bps per side (decision level)")
    for name in prop.STRATEGIES[:2]:
        assert f"| {name} |" in decision[1]
        assert f"| {name} |" in decision[5]
    assert "None" not in decision[1]
    other = prop.cost_sections(store, inputs, "10 bps", prop.Costs(5.0, 5.0), rules_)
    assert other[0] == "## 10 bps per side: the size with the best weak-quartile pass rate per strategy"


def test_the_reports_list_every_strategy_under_every_cost_level(tmp_path, monkeypatch):

    store, _inputs = world(tmp_path)
    few = prop.family()[:2] + prop.decision_family()[:1]
    monkeypatch.setattr(prop, "family", lambda: few)
    monkeypatch.setattr(prop, "SIZES", (0.5,))
    monkeypatch.setattr(prop, "STRATEGIES", prop.STRATEGIES[:2])
    levels = (("10 bps", prop.Costs(5.0, 5.0)), ("30 bps", prop.Costs(20.0, 10.0)))
    monkeypatch.setattr(prop, "COST_LEVELS", levels)
    layers = prop.prop_layers_report(store, argparse.Namespace())
    assert layers.count("## 10 bps per side") == 1
    assert layers.count("## 30 bps per side (decision level)") == 1
    assert layers.count("(decision level)") == 1
    assert "XX" not in layers
    tables = [part for part in layers.split("\n\n") if part.startswith("| strategy | layers |")]
    assert len(tables) == 2  # one layer table per cost level, each with every strategy and layer set
    for table in tables:
        for name in prop.STRATEGIES:
            assert table.count(f"| {name} |") == len(prop.VARIANTS)
        assert table.splitlines()[0].count("|") == len(prop.LayerRow._fields) + 1
    report = prop.prop_report(store, argparse.Namespace())
    assert report.count("### 10 bps per side: which rule features bind") == 1
    assert report.count("### 30 bps per side: which rule features bind") == 1
    factor = report.split("### 30 bps per side: which rule features bind (descriptive)")[1].split("###")[0]
    for name in prop.STRATEGIES:
        assert f"| {name} | 0.5 |" in factor  # the picked strategy and its size head every factor row


def test_paths_keep_every_field_through_from_daily_scaled_and_window():
    paths = prop.Paths.from_daily([1, -1, 2], worst=[0, -2, 1], funding=[1, 0, 0], per_side=0.002)
    assert paths.daily.dtype == float
    assert paths.lows.dtype == float
    assert paths.funding.dtype == float
    assert paths.per_side == 0.002
    assert paths.closes[:, -1].tolist() == [1.0, -1.0, 2.0]
    assert paths.lows[:, 0].tolist() == [0.0, -2.0, 1.0]
    half = paths.scaled(0.5)
    assert half.closes.tolist() == (paths.closes * 0.5).tolist()
    assert half.lows.tolist() == (paths.lows * 0.5).tolist()
    assert half.funding.tolist() == [0.5, 0.0, 0.0]
    assert half.per_side == 0.002
    kept = paths.window(np.array([True, False, True]))
    assert kept.daily.tolist() == [1.0, 2.0]
    assert kept.closes.tolist() == paths.closes[[0, 2]].tolist()
    assert kept.lows.tolist() == paths.lows[[0, 2]].tolist()
    assert kept.funding.tolist() == [1.0, 0.0]
    assert kept.per_side == 0.002


def test_the_funded_year_starts_the_day_after_the_pass_not_before_it():
    # A ten-day climb at days 100..109 is the only thing that ever happens; every start before it passes on
    # the day the climb completes, and its funded year is then all zeros: nothing to pay, nothing to breach.
    daily = np.zeros(1300)
    daily[100:110] = 0.01
    s = prop.score_rules(prop.Paths.from_daily(daily), RULE)
    assert s.p_pass == pytest.approx(8 / s.starts)  # starts 0, 14, ..., 98
    assert s.p_survive == 1.0
    assert s.income == 0.0  # a funded year placed before the pass would have been paid the climb
