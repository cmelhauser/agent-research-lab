"""Probability of Backtest Overfitting by combinatorially symmetric cross-validation.

Bailey, Borwein, Lopez de Prado and Zhu (2017). Given the returns of every
configuration that was tried, split time into S blocks and, for every way of
choosing half of them as in-sample, ask where the in-sample winner ranks
out-of-sample. PBO is the share of splits where it ranks at or below the median.
"""

from __future__ import annotations

from itertools import combinations, pairwise
from typing import NamedTuple

import numpy as np

from lab.errors import DataError


class Pbo(NamedTuple):
    """Result of a CSCV run."""

    pbo: float
    splits: int
    mean_logit: float


def _block_sharpes(sums: np.ndarray, squares: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """Sharpe per configuration from aggregated block sums (rows: blocks chosen)."""
    n = counts.sum()
    mean = sums.sum(axis=0) / n
    var = np.maximum(squares.sum(axis=0) / n - mean**2, 0.0)
    std = np.sqrt(var)
    return np.divide(mean, std, out=np.zeros_like(mean), where=std > 1e-12 * np.maximum(np.abs(mean), 1e-12))


class _Blocks(NamedTuple):
    """Per-block aggregates, rows are blocks and columns are configurations."""

    sums: np.ndarray
    squares: np.ndarray
    counts: np.ndarray

    def sharpes(self, blocks: list[int]) -> np.ndarray:
        """Sharpe per configuration over the chosen blocks."""
        return _block_sharpes(self.sums[blocks], self.squares[blocks], self.counts[blocks])


def _split_logit(blocks: _Blocks, chosen: tuple[int, ...], n_blocks: int) -> float:
    """Logit of the in-sample winner's relative out-of-sample rank for one split."""
    inside = list(chosen)
    outside = [b for b in range(n_blocks) if b not in chosen]
    winner = int(np.argmax(blocks.sharpes(inside)))
    oos = blocks.sharpes(outside)
    rank = float((oos <= oos[winner]).sum()) / (oos.size + 1)
    return float(np.log(rank / (1.0 - rank)))


def pbo_cscv(returns: np.ndarray, n_blocks: int = 16) -> Pbo:
    """PBO for a T x N matrix of per-period returns (one column per configuration)."""
    if returns.ndim != 2 or returns.shape[1] < 2:
        raise DataError("PBO needs a matrix with at least two configurations")
    if n_blocks < 2 or n_blocks % 2:
        raise DataError("n_blocks must be an even number of at least 2")
    if returns.shape[0] < n_blocks:
        raise DataError("fewer observations than blocks")
    edges = np.linspace(0, returns.shape[0], n_blocks + 1).astype(int)
    parts = [returns[a:b] for a, b in pairwise(edges)]
    blocks = _Blocks(
        np.array([p.sum(axis=0) for p in parts]),
        np.array([(p**2).sum(axis=0) for p in parts]),
        np.array([len(p) for p in parts], float),
    )
    logit = np.array(
        [_split_logit(blocks, c, n_blocks) for c in combinations(range(n_blocks), n_blocks // 2)]
    )
    return Pbo(float((logit <= 0).mean()), len(logit), float(logit.mean()))
