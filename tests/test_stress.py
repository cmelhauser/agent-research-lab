"""Stress tests of the classical rule: banding, tables and the bootstrap."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, stress


def test_banded_trades_only_on_big_changes_or_flat_transitions():
    target = pd.Series([0.0, 0.5, 0.52, 0.56, 0.8, 0.79, 0.0, 0.3, 0.31])
    out = stress.banded(target, 0.1)
    assert out.tolist() == [0.0, 0.5, 0.5, 0.5, 0.8, 0.8, 0.0, 0.3, 0.3]
    assert stress.banded(target, 0.0).tolist() == target.tolist()


def test_rule_matches_the_classical_candidate_at_defaults():
    close = prices()["close"]
    expected = classical.rules(close)[classical.CANDIDATE]
    pd.testing.assert_series_equal(stress.rule(close), expected)
    assert stress.rule(close, 100, 0.6).sum() >= stress.rule(close, 100, 0.3).sum()


def test_tables_have_the_documented_shapes():
    bars = prices(700, seed=3).reset_index(drop=True)
    costs = stress.cost_table(bars)
    assert [row[0] for row in costs] == list(stress.COST_LEVELS)
    assert costs[0][1] >= costs[-1][1]  # higher costs never help
    neighbours = stress.neighbour_table(bars)
    assert [row[0] for row in neighbours] == list(stress.WINDOWS)
    assert all(len(row) == 1 + len(stress.TARGETS) for row in neighbours)
    bands = stress.band_table(bars)
    assert bands[0][4] >= bands[-1][4]  # a wider band trades less


def test_bootstrap_sees_a_clear_advantage_and_a_clear_non_advantage():
    rng = np.random.default_rng(0)
    base = rng.normal(0.0005, 0.02, 1500)
    better = base + 0.001
    result = stress.bootstrap(better, base)
    assert result.p_better_sharpe > 0.95
    assert result.sharpe_diff_low > 0
    same = stress.bootstrap(base, base)
    assert same.p_better_sharpe == 0.0  # identical series are never strictly better
    assert same.p_smaller_drawdown == 0.0


def test_row_statistics_match_scalar_ones():
    rng = np.random.default_rng(1)
    rows = rng.normal(0.001, 0.02, (3, 400))
    for i in range(3):
        series = pd.Series(rows[i])
        assert stress.sharpe_rows(rows)[i] == pytest.approx(stress.annualized_sharpe(series, stress.PER_YEAR))
        assert stress.drawdown_rows(rows)[i] == pytest.approx(stress.max_drawdown(series))


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900), [EVENT_TIME])
    out = tmp_path / "s.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "classical-stress", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("## Costs", "## Nearby parameters", "## Rebalance band", "## Block bootstrap"):
        assert heading in text
    assert stress.stress_report(store, argparse.Namespace()).startswith("# Stress tests")
    assert Costs(5.0, 5.0) == stress.BASE_COSTS
