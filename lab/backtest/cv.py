"""Purged k-fold with embargo, and combinatorial purged cross-validation (CPCV).

Each sample i carries a label that looks `horizon` bars ahead, so it spans bars
[i, i + horizon]. A training sample is purged when its span overlaps a test
sample's span, and samples just after each test fold are embargoed.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import combinations, pairwise
from math import comb

import numpy as np

from lab.errors import DataError


def _fold_edges(n: int, k: int) -> np.ndarray:
    """The `k + 1` edges of `k` contiguous, near-equal folds over `n` samples."""
    if k < 2 or k > n:
        raise DataError("k must be between 2 and the number of samples")
    return np.linspace(0, n, k + 1).astype(int)


def purged_split(n: int, test: np.ndarray, horizon: int, embargo: int) -> np.ndarray:
    """Training indices for a test set: drop spans overlapping it, plus the embargo after each run."""
    is_test = np.zeros(n, bool)
    is_test[test] = True
    blocked = is_test.copy()
    for i in np.flatnonzero(is_test):
        blocked[max(0, i - horizon) : i] = True  # their labels reach into the test sample
        blocked[i + 1 : i + 1 + max(horizon, embargo)] = (
            True  # the test label reaches into them, plus the embargo
        )
    return np.flatnonzero(~blocked)


def purged_kfold(n: int, k: int, horizon: int, embargo: int = 0) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Contiguous k folds; yields (train, test) index arrays. Never shuffles."""
    edges = _fold_edges(n, k)
    for a, b in pairwise(edges):
        test = np.arange(a, b)
        yield purged_split(n, test, horizon, embargo), test


def cpcv_splits(n: int, groups: int, test_groups: int) -> list[tuple[tuple[int, ...], np.ndarray]]:
    """All C(groups, test_groups) test sets, as (group ids, sample indices)."""
    if not 0 < test_groups < groups:
        raise DataError("test_groups must be between 1 and groups - 1")
    edges = _fold_edges(n, groups)
    spans = [np.arange(a, b) for a, b in pairwise(edges)]
    return [
        (combo, np.concatenate([spans[g] for g in combo]))
        for combo in combinations(range(groups), test_groups)
    ]


def cpcv_paths(groups: int, test_groups: int) -> list[dict[int, tuple[int, ...]]]:
    """Backtest paths: each maps every group to the split that supplies its out-of-sample segment.

    There are C(groups - 1, test_groups - 1) paths; every path covers every group exactly once.
    """
    combos = list(combinations(range(groups), test_groups))
    paths = [{} for _ in range(comb(groups - 1, test_groups - 1))]
    for group in range(groups):
        holders = [c for c in combos if group in c]
        for path, combo in zip(paths, holders, strict=True):
            path[group] = combo
    return paths
