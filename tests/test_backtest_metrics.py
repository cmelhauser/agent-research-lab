"""Sharpe-family statistics, PBO and cross-validation splits."""

import math

import numpy as np
import pandas as pd
import pytest

from lab.backtest import cv, metrics, pbo
from lab.errors import DataError


def test_sharpe_basics():
    assert metrics.sharpe(pd.Series([1.0, 1.0, 1.0])) == 0.0
    assert metrics.sharpe(pd.Series([1.0])) == 0.0
    r = pd.Series([0.01, 0.03, -0.01, 0.02])
    assert metrics.sharpe(r) == pytest.approx(r.mean() / r.std(ddof=1))
    assert metrics.annualized_sharpe(r, 365) == pytest.approx(metrics.sharpe(r) * math.sqrt(365))


def testmoments_degenerate_inputs():
    assert metrics.moments(pd.Series([0.1, 0.1, 0.1, 0.1]))[2:] == (0.0, 3.0)
    assert metrics.moments(pd.Series([0.1, 0.2]))[2:] == (0.0, 3.0)


def fixedmoments(monkeypatch, n=250, sr=0.1, skew=0.0, kurt=3.0):
    monkeypatch.setattr(metrics, "moments", lambda _r: (n, sr, skew, kurt))


def test_psr_matches_a_hand_calculation(monkeypatch):
    fixedmoments(monkeypatch)
    # z = 0.1 * sqrt(249) / sqrt(1 + 0.5 * 0.01) = 1.5741 -> Phi = 0.94228
    assert metrics.probabilistic_sharpe(pd.Series([0.0])) == pytest.approx(0.94228, abs=1e-4)
    assert metrics.probabilistic_sharpe(pd.Series([0.0]), benchmark=0.1) == pytest.approx(0.5)


def test_psr_penalises_fat_tails_and_short_samples(monkeypatch):
    fixedmoments(monkeypatch, kurt=3.0)
    normal = metrics.probabilistic_sharpe(pd.Series([0.0]))
    fixedmoments(monkeypatch, kurt=12.0, skew=-1.0)
    assert metrics.probabilistic_sharpe(pd.Series([0.0])) < normal


def test_psr_needs_a_few_observations():
    assert metrics.probabilistic_sharpe(pd.Series([0.01, 0.02])) == 0.5


def test_expected_max_sharpe():
    assert 2.4 < metrics.expected_max_sharpe(100, 1.0) < 2.6  # E[max of 100 standard normals] is about 2.5
    assert metrics.expected_max_sharpe(1, 1.0) == 0.0
    assert metrics.expected_max_sharpe(50, 0.0) == 0.0
    assert metrics.expected_max_sharpe(50, 4.0) == pytest.approx(2 * metrics.expected_max_sharpe(50, 1.0))


def test_deflated_sharpe_falls_as_trials_grow():
    rng = np.random.default_rng(0)
    r = pd.Series(rng.normal(0.001, 0.01, 1500))
    psr = metrics.probabilistic_sharpe(r)
    few = metrics.deflated_sharpe(r, 2, 0.0004)
    many = metrics.deflated_sharpe(r, 500, 0.0004)
    assert many < few <= psr
    assert metrics.deflated_sharpe(r, 1, 0.0004) == pytest.approx(psr)


def test_min_track_record(monkeypatch):
    fixedmoments(monkeypatch)
    # 1 + (1 + 0.005) * (1.6449 / 0.1) ** 2 = 272.9
    assert metrics.min_track_record(pd.Series([0.0])) == pytest.approx(272.9, abs=0.1)
    assert metrics.min_track_record(pd.Series([0.0]), benchmark=0.1) == math.inf
    assert metrics.min_track_record(pd.Series([0.0]), confidence=0.5) < 3


def test_max_drawdown():
    assert metrics.max_drawdown(pd.Series([0.1, -0.5, 0.2])) == pytest.approx(0.5)
    assert metrics.max_drawdown(pd.Series([0.1, 0.1])) == 0.0
    assert metrics.max_drawdown(pd.Series([], dtype=float)) == 0.0


def test_pbo_is_about_half_for_pure_noise():
    # A single draw is very noisy (the splits overlap heavily); the average over draws is not.
    draws = [pbo.pbo_cscv(np.random.default_rng(s).normal(size=(400, 12)), n_blocks=8) for s in range(25)]
    assert all(d.splits == 70 for d in draws)
    assert 0.35 < np.mean([d.pbo for d in draws]) < 0.65


def test_pbo_is_zero_when_one_configuration_is_genuinely_better():
    rng = np.random.default_rng(2)
    noise = rng.normal(0, 1, size=(800, 6))
    noise[:, 0] += 0.5
    assert pbo.pbo_cscv(noise, n_blocks=8).pbo == 0.0


def test_pbo_handles_flat_configurations():
    flat = np.zeros((40, 3))
    flat[:, 0] = np.tile([0.1, -0.1], 20)
    assert pbo.pbo_cscv(flat, n_blocks=4).splits == 6


@pytest.mark.parametrize(
    ("matrix", "blocks", "message"),
    [
        (np.zeros(10), 4, "at least two configurations"),
        (np.zeros((10, 1)), 4, "at least two configurations"),
        (np.zeros((10, 2)), 3, "even number"),
        (np.zeros((10, 2)), 0, "even number"),
        (np.zeros((3, 2)), 4, "fewer observations"),
    ],
)
def test_pbo_rejects_bad_input(matrix, blocks, message):
    with pytest.raises(DataError, match=message):
        pbo.pbo_cscv(matrix, n_blocks=blocks)


def test_purged_kfold_removes_overlap_and_embargo():
    n, horizon, embargo = 100, 5, 3
    folds = list(cv.purged_kfold(n, 5, horizon, embargo))
    assert [len(test) for _, test in folds] == [20] * 5
    for train, test in folds:
        assert not set(train) & set(test)
        for i in train:  # no training label span reaches into the test fold
            assert not set(range(i, i + horizon + 1)) & set(test) or i in test
        after = range(test[-1] + 1, test[-1] + 1 + embargo)
        assert not set(train) & set(after)
        for i in (
            test
        ):  # and no test label span reaches into a training sample either (spans are [j, j + horizon])
            assert all(j > i + horizon or j + horizon < i for j in train)
    first_train = folds[0][0]
    assert first_train.min() == 20 + max(
        horizon, embargo
    )  # nothing before the first fold; the last test span after it


def test_purged_kfold_rejects_bad_k():
    with pytest.raises(DataError, match="k must be"):
        list(cv.purged_kfold(10, 1, 1))
    with pytest.raises(DataError, match="k must be"):
        list(cv.purged_kfold(10, 11, 1))


def test_cpcv_counts_and_paths():
    splits = cv.cpcv_splits(120, groups=6, test_groups=2)
    assert len(splits) == 15
    assert all(len(idx) == 40 for _, idx in splits)
    paths = cv.cpcv_paths(6, 2)
    assert len(paths) == 5
    for path in paths:
        assert sorted(path) == list(range(6))  # every group exactly once
        assert all(group in combo for group, combo in path.items())
    used = {combo for path in paths for combo in path.values()}
    assert used == {combo for combo, _ in splits}


def test_cpcv_rejects_bad_test_groups():
    with pytest.raises(DataError, match="test_groups"):
        cv.cpcv_splits(100, 4, 4)
    with pytest.raises(DataError, match="test_groups"):
        cv.cpcv_splits(100, 4, 0)


def test_a_loss_on_the_first_bar_is_a_drawdown_from_the_starting_capital():
    assert metrics.max_drawdown(pd.Series([-0.5, 0.0])) == pytest.approx(0.5)
    assert metrics.max_drawdown(pd.Series([0.1, -0.5, 0.2])) == pytest.approx(0.5)
    assert metrics.max_drawdown(pd.Series([0.1, 0.1])) == 0.0
    assert metrics.max_drawdown(pd.Series([], dtype=float)) == 0.0


def test_a_constant_return_series_has_no_sharpe_not_an_astronomical_one():
    for n in (10, 100):
        assert metrics.sharpe(pd.Series([0.001] * n)) == 0.0  # float noise in std must not become 1e15
    assert metrics.sharpe(pd.Series([0.0] * 10)) == 0.0
    assert metrics.sharpe(pd.Series([0.001, 0.003] * 20)) > 0.0
    assert metrics.moments(pd.Series([0.001] * 10))[2:] == (0.0, 3.0)
