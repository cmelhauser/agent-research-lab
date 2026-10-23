# pylint: disable=protected-access
"""Exact values and boundaries in the performance statistics that mutation testing showed were unpinned.

Expected numbers are computed here from the definitions with numpy, not by calling the code under test.
"""

import math

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from lab.backtest import metrics


def test_spread_uses_the_requested_degrees_of_freedom_and_tells_noise_from_a_real_spread():
    values = np.array([1.0, 2.0, 3.0, 4.0])
    assert metrics.spread(values) == pytest.approx(np.sqrt(1.25))
    assert metrics.spread(values, ddof=1) == pytest.approx(np.sqrt(5.0 / 3.0))
    assert metrics.spread(np.full(50, 0.01)) == 0.0
    tiny = 0.01 + np.array([0.0, 1e-12] * 10)  # a real spread of 5e-13 on a mean of 0.01
    assert metrics.spread(tiny) == pytest.approx(5e-13, rel=1e-3)
    centred = np.array([1e-13, -1e-13] * 10)  # mean zero: the absolute floor, not the mean, decides
    assert metrics.spread(centred) == pytest.approx(1e-13, rel=1e-6)


def test_sharpe_needs_two_observations_and_is_the_mean_over_the_sample_deviation():
    assert metrics.sharpe(pd.Series([0.01])) == 0.0
    two = pd.Series([0.01, 0.03])
    assert metrics.sharpe(two) == pytest.approx(0.02 / np.std([0.01, 0.03], ddof=1))
    assert metrics.sharpe(pd.Series([0.02] * 10)) == 0.0
    assert metrics.sharpe(pd.Series([0.01, np.nan, 0.03])) == pytest.approx(metrics.sharpe(two))
    assert metrics.annualized_sharpe(two, 252) == pytest.approx(metrics.sharpe(two) * math.sqrt(252))


def raw_kurtosis(values):
    centred = np.asarray(values, float) - np.mean(values)
    return float(np.mean(centred**4) / np.mean(centred**2) ** 2)


def test_moments_give_skew_from_three_points_and_raw_kurtosis_from_four():
    three = pd.Series([0.001, 0.002, 0.009])
    n, _, skew, kurt = metrics.moments(three)
    assert n == 3
    assert skew == pytest.approx(float(sps.skew([0.001, 0.002, 0.009])))
    assert skew > 0.5
    assert kurt == 3.0  # four points are needed for a kurtosis
    four = pd.Series([0.001, 0.002, 0.003, 0.010])
    _, _, skew4, kurt4 = metrics.moments(four)
    assert kurt4 == pytest.approx(raw_kurtosis(four))
    assert kurt4 != 3.0
    assert skew4 > 0.5
    assert metrics.moments(pd.Series([0.001, 0.009]))[2:] == (0.0, 3.0)
    flat = metrics.moments(pd.Series([0.01] * 6))
    assert flat[2:] == (0.0, 3.0)


def test_the_standard_error_factor_follows_its_formula_and_is_floored():
    assert metrics._sr_std(2.0, 1.0, 4.0) == pytest.approx(math.sqrt(1.0 - 2.0 + 0.75 * 4.0))
    assert metrics._sr_std(10.0, 5.0, 1.0) == pytest.approx(1e-6)


def test_the_probabilistic_sharpe_is_a_half_below_three_observations_and_computed_from_three():
    assert metrics.probabilistic_sharpe(pd.Series([0.01, 0.02])) == 0.5
    three = pd.Series([0.01, 0.02, 0.03])
    n, sr, skew, kurt = metrics.moments(three)
    z = sr * math.sqrt(n - 1) / metrics._sr_std(sr, skew, kurt)
    assert metrics.probabilistic_sharpe(three) == pytest.approx(float(sps.norm.cdf(z)))
    assert metrics.probabilistic_sharpe(three) != 0.5


def test_the_best_of_chance_trials_is_zero_for_one_trial_or_no_variance_and_positive_from_two():
    assert metrics.expected_max_sharpe(1, 0.04) == 0.0
    assert metrics.expected_max_sharpe(10, 0.0) == 0.0
    assert metrics.expected_max_sharpe(10, -0.5) == 0.0
    two = metrics.expected_max_sharpe(2, 0.04)
    expected = 0.2 * (
        (1 - metrics.EULER_GAMMA) * sps.norm.ppf(0.5)
        + metrics.EULER_GAMMA * sps.norm.ppf(1 - 1 / (2 * math.e))
    )
    assert two == pytest.approx(expected)
    assert two != 0.0


def test_the_minimum_track_record_follows_the_formula_against_a_benchmark():
    returns = pd.Series([0.01, 0.02, 0.0, 0.03, 0.015, 0.025, -0.005, 0.02])
    _, sr, skew, kurt = metrics.moments(returns)
    z = float(sps.norm.ppf(0.95))
    for benchmark in (0.0, 0.05):
        expected = 1.0 + metrics._sr_std(sr, skew, kurt) ** 2 * (z / (sr - benchmark)) ** 2
        assert metrics.min_track_record(returns, benchmark) == pytest.approx(expected)
    assert metrics.min_track_record(returns, benchmark=sr + 0.1) == math.inf
    assert metrics.min_track_record(pd.Series([-0.01, -0.02, -0.03])) == math.inf


def test_the_maximum_drawdown_treats_a_missing_return_as_flat_and_the_start_as_a_peak():
    # equity 0.9, 0.9, 0.945, 0.8505 against a starting peak of 1; a gain filled in for the gap hides it
    assert metrics.max_drawdown(pd.Series([-0.1, np.nan, 0.05, -0.1])) == pytest.approx(1 - 0.8505)
    assert metrics.max_drawdown(pd.Series([-0.2, 0.1])) == pytest.approx(0.2)
    assert metrics.max_drawdown(pd.Series(dtype=float)) == 0.0
