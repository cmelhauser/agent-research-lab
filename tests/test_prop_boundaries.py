"""Boundaries and exact values in the prop-firm simulator that mutation testing showed no test pinned down.

Each case is a few days of hand-built returns whose outcome follows from the rule shape by arithmetic.
"""

import numpy as np
import pytest

from lab.research import prop
from lab.research.prop import BOTH, NONE, Paths, Phase, RuleSet

TYPICAL = prop.RuleSet((0.10,), 0.05, 0.10, False, (0, 0.0), None, None)
WIDE = RuleSet((0.30,), 0.20, 0.10, False, (0, 0.0), None, None)  # a 20% cap so only the floor can bite
TRAILING = RuleSet((0.50,), 0.20, 0.10, True, (0, 0.0), None, None)


def flat_then(*moves, length=60):
    daily = np.zeros(length)
    daily[: len(moves)] = moves
    return Paths.from_daily(daily)


def phase(paths, spec, target=0.5):
    return prop.run_phase(paths, spec, target, np.array([0]), NONE)


def test_a_day_that_loses_exactly_the_cap_is_a_breach_and_one_cent_less_is_not():
    assert phase(flat_then(-0.05), TYPICAL).result[0] == 0
    assert phase(flat_then(-0.0499), TYPICAL).result[0] == -1


def test_an_equity_that_lands_exactly_on_the_floor_is_not_a_breach_but_one_below_is():
    assert phase(flat_then(-0.10), WIDE).result[0] == -1  # 1.0 - 0.10 = the 0.90 floor, not under it
    assert phase(flat_then(-0.1001), WIDE).result[0] == 0


def test_a_static_floor_does_not_follow_the_peak_and_a_trailing_one_does():
    moves = (0.2, -0.12)  # a high of 1.2, then a fall to 1.056
    static = RuleSet((0.50,), 0.20, 0.10, False, (0, 0.0), None, None)
    assert phase(flat_then(*moves), static).result[0] == -1
    assert phase(flat_then(*moves), TRAILING).result[0] == 0


def test_a_phase_that_runs_out_of_data_exactly_on_its_time_limit_is_open_not_failed():
    limited = RuleSet((0.50,), 0.20, 0.10, False, (0, 0.0), 10, None)
    outcome = prop.run_phase(Paths.from_daily(np.zeros(10)), limited, 0.5, np.array([0]), NONE)
    assert outcome.result[0] == -1
    assert outcome.days[0] == 10
    clock_ran_out = prop.run_phase(Paths.from_daily(np.zeros(12)), limited, 0.5, np.array([0]), NONE)
    assert clock_ran_out.result[0] == 0


def test_the_days_known_are_counted_per_start():
    paths = Paths.from_daily(np.zeros(10))
    outcome = prop.run_phase(paths, TYPICAL, 0.5, np.array([0, 6]), NONE)
    assert list(outcome.result) == [-1, -1]
    assert list(outcome.days) == [10, 4]


def test_the_default_horizon_is_the_challenge_and_the_funded_horizon_is_a_year():
    paths = Paths.from_daily(np.zeros(800))
    challenge, _ = prop.simulate(paths, TYPICAL, np.array([0]), NONE)
    funded, _ = prop.simulate(paths, TYPICAL, np.array([0]), NONE, funded=True)
    assert challenge.returns.shape[1] == prop.HORIZON
    assert funded.returns.shape[1] == prop.FUNDED_DAYS


def test_an_evaluation_applies_the_layers_to_every_phase():
    rng = np.random.default_rng(3)
    paths = Paths.from_daily(rng.normal(0.002, 0.02, 900))
    starts = np.arange(0, 400, 14)
    layered = prop.run_evaluation(paths, TYPICAL, starts, BOTH)
    plain = prop.run_evaluation(paths, TYPICAL, starts, NONE)
    assert not (layered.result == plain.result).all()  # the layers change something here
    direct = prop.run_phase(paths, TYPICAL, 0.10, starts, BOTH)
    assert list(layered.result) == list(direct.result)
    assert list(layered.days) == list(direct.days)


def phase_of(returns, equity):
    n = len(equity)
    return Phase(
        np.array([returns], float), np.array([equity], float), np.zeros((1, n), bool), np.ones((1, n), bool)
    )


def reached(returns, equity, spec, target):
    return list(prop.reached_target(phase_of(returns, equity), spec, target)[0])


def test_the_target_is_reached_on_the_day_equity_equals_it_and_not_before():
    spec = RuleSet((0.02,), 0.05, 0.10, False, (0, 0.0), None, None)
    assert reached([0.01, 0.0099], [1.01, 1.02], spec, 0.02) == [False, True]


def test_qualifying_days_count_a_day_that_earned_exactly_the_minimum_and_need_the_stated_number():
    spec = RuleSet((0.02,), 0.05, 0.10, False, (1, 0.01), None, None)
    assert reached([0.01, 0.0099], [1.01, 1.02], spec, 0.02) == [False, True]  # day one earned exactly 0.01
    needs_two = RuleSet((0.02,), 0.05, 0.10, False, (2, 0.01), None, None)
    assert reached([0.01, 0.0099], [1.01, 1.02], needs_two, 0.02) == [False, False]  # only one such day
    assert reached([0.01, 0.0100001], [1.01, 1.02], needs_two, 0.02) == [False, True]


def test_the_consistency_rule_compares_the_best_day_with_the_total_profit_and_never_replaces_the_target():
    even = RuleSet((0.5,), 0.6, 0.10, False, (0, 0.0), None, 1.0)
    assert reached([0.5], [1.5], even, 0.5) == [True]  # best day 0.5 against total profit 0.5: equal passes
    assert reached([0.5], [1.4999], even, 0.5) == [False]
    assert reached([0.1], [1.1], even, 0.2) == [False]  # consistent, but the target is not reached
    one_day_of_two = RuleSet((0.5,), 0.6, 0.10, False, (0, 0.0), None, 0.4)
    assert reached([0.5], [1.5], one_day_of_two, 0.5) == [False]  # one day made all of the profit


def test_the_sizer_cuts_with_volatility_and_with_the_distance_to_the_floor():
    spec = TYPICAL
    equity, floor = np.array([1.0, 1.05, 1.2]), np.array([0.9, 0.9, 0.9])
    calm = prop.sizer_scale(equity, floor, np.array([0.0, 0.0, 0.0]), spec)
    assert list(calm) == pytest.approx([1.0, 1.0, 1.0])
    near = prop.sizer_scale(np.array([0.95]), np.array([0.9]), np.array([0.0]), spec)
    assert near[0] == pytest.approx(0.5)  # half the initial distance to the floor
    volatile = prop.sizer_scale(np.array([1.0]), np.array([0.9]), np.array([0.04]), spec)
    assert volatile[0] == pytest.approx(0.05 / (prop.SIGMA_MULTIPLE * 0.04))
    assert prop.sizer_scale(np.array([0.8]), np.array([0.9]), np.array([0.01]), spec)[0] == 0.0


def test_realised_volatility_is_the_twenty_day_sample_deviation_known_at_the_start_of_the_day():
    rng = np.random.default_rng(1)
    daily = rng.normal(0, 0.01, 40)
    sigma = prop.realised_sigma(daily)
    assert np.isnan(sigma[: prop.SIGMA_DAYS]).all()
    assert sigma[prop.SIGMA_DAYS] == pytest.approx(np.std(daily[: prop.SIGMA_DAYS], ddof=1))
    assert sigma[30] == pytest.approx(np.std(daily[10:30], ddof=1))


def test_the_first_true_is_per_row_and_the_row_length_when_there_is_none():
    mask = np.array([[False, True, True], [False, False, False], [True, False, False]])
    assert list(prop.first_true(mask)) == [1, 3, 0]
    assert list(prop.first_true(np.zeros((2, 4), bool))) == [4, 4]


def test_a_row_minimum_ignores_gaps_and_is_missing_for_an_empty_row():
    values = np.array([[np.nan, -0.02, 0.01], [np.nan, np.nan, np.nan], [0.03, 0.02, np.nan]])
    got = prop.row_min(values)
    assert got[0] == -0.02
    assert np.isnan(got[1])
    assert got[2] == 0.02


def lows_with(row, hour, value, size=24):
    lows = np.full((len(row), size), 0.0)
    lows[np.arange(len(row)), hour] = value
    return lows


def test_the_guard_fills_at_the_first_hour_the_low_reaches_the_trigger_and_includes_that_hour():
    trigger = np.array([-0.03, -0.03])
    lows = np.zeros((2, 24))
    lows[0, 5] = -0.03  # exactly the trigger counts
    lows[0, 9] = -0.06
    lows[1] = -0.01  # never reaches it
    closes = np.zeros((2, 24))
    closes[0, 5], closes[0, 9] = -0.025, -0.05
    closes[1, 23], closes[1, 22] = 0.004, 0.003
    hit, fill, before = prop.guard_fill(lows, closes, trigger, stop=False)
    assert list(hit) == [True, False]
    assert fill[0] == -0.025  # the close of the hour that crossed
    assert fill[1] == 0.004  # no crossing: the last hour of the day
    assert before[0] == -0.03  # the worst point up to and including the crossing hour
    assert before[1] == -0.01
    _, at_trigger, _ = prop.guard_fill(lows, closes, trigger, stop=True)
    assert list(at_trigger) == [-0.03, -0.03]


def test_the_guard_falls_back_to_the_low_when_the_crossing_hour_has_no_close():
    lows = np.zeros((1, 24))
    lows[0, 3] = -0.04
    closes = np.zeros((1, 24))
    closes[0, 3] = np.nan
    _, fill, before = prop.guard_fill(lows, closes, np.array([-0.03]), stop=False)
    assert fill[0] == -0.04
    assert before[0] == -0.04


def test_a_day_is_scaled_charged_funding_and_flattened_by_the_guard_at_the_trigger_hour():
    lows = np.zeros((2, 24))
    lows[0, 4] = -0.08
    closes = np.zeros((2, 24))
    closes[0, 4] = -0.06
    daily = np.array([-0.02, 0.01])
    funding = np.array([0.001, 0.002])
    scale = np.array([0.5, 1.0])
    cap_r = np.array([0.05, 0.05])
    plain = prop.day_result((daily, closes, lows, funding), scale, cap_r, NONE, 0.003)
    assert plain.returns == pytest.approx([-0.01 - 0.0005, 0.01 - 0.002])
    assert plain.worst == pytest.approx([-0.04, 0.0])
    guarded = prop.day_result((daily, closes, lows, funding), scale, cap_r, BOTH, 0.003)
    flatten = 2.0 * 0.003 * 0.5
    assert guarded.returns[0] == pytest.approx(-0.06 * 0.5 - flatten - 0.0005)
    assert guarded.returns[1] == pytest.approx(plain.returns[1])
    assert guarded.worst[0] == pytest.approx(min(-0.08 * 0.5, -0.06 * 0.5))


def test_a_day_with_no_hourly_path_is_judged_on_its_close_and_a_nan_day_is_never_flattened():
    lows = np.full((2, 24), np.nan)
    closes = np.full((2, 24), np.nan)
    daily = np.array([-0.02, np.nan])
    got = prop.day_result((daily, closes, lows, np.zeros(2)), np.ones(2), np.full(2, 0.05), BOTH, 0.003)
    assert got.worst[0] == pytest.approx(-0.02)
    assert got.returns[0] == pytest.approx(-0.02)
    assert np.isnan(got.returns[1])


def test_payouts_take_the_profit_above_the_start_up_to_the_cap():
    capped = RuleSet((0.1,), 0.05, 0.10, False, (0, 0.0), None, None, 0.03)
    equity, paid = prop.take_payouts(np.array([1.10, 0.97]), np.array([0.0, 0.01]), capped)
    assert equity == pytest.approx([1.07, 0.97])
    assert paid == pytest.approx([0.03, 0.01])
    free_equity, free_paid = prop.take_payouts(np.array([1.10]), np.array([0.0]), TYPICAL)
    assert free_equity == pytest.approx([1.0])
    assert free_paid == pytest.approx([0.10])


def test_a_funded_account_is_paid_only_if_it_has_not_breached_up_to_and_including_the_payout_day():
    gain = 0.003
    ok_then_loss_next_day = np.full(120, gain)
    ok_then_loss_next_day[30] = -0.06  # a breach on day 31, after the first payout on day 30
    on_the_day = np.full(120, gain)
    on_the_day[29] = -0.06  # a breach on the payout day itself
    earlier = np.full(120, gain)
    earlier[10] = -0.06  # a breach before the payout day
    for daily, paid in ((ok_then_loss_next_day, True), (on_the_day, False), (earlier, False)):
        _, took = prop.simulate(Paths.from_daily(daily), TYPICAL, np.array([0]), NONE, funded=True)
        assert bool(took[0] > 0) is paid
    both = Paths.from_daily(np.concatenate([earlier, np.full(120, gain)]))
    _, took = prop.simulate(both, TYPICAL, np.array([0, 120]), NONE, funded=True)
    assert took[0] == 0.0  # the first start breached; it must not be paid because the second did not
    assert took[1] > 0.0
