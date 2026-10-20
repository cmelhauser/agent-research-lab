"""The long-history swarm check: funding fill, member returns, windows, rows and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_diversifiers import write_store
from test_prop import funding_frame, with_hourly_and_funding

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import prop, swarm_long

SHORT, LONG = pd.Timestamp("2019-09-01", tz="UTC"), pd.Timestamp("2019-01-01", tz="UTC")


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return with_hourly_and_funding(write_store(tmp_path_factory.mktemp("long")))


@pytest.fixture(scope="module")
def rows(store):
    mp = pytest.MonkeyPatch()
    mp.setattr(swarm_long, "START_SHORT", SHORT)
    mp.setattr(swarm_long, "START_LONG", LONG)
    yield swarm_long.build_rows(store)
    mp.undo()


def test_funding_before_the_series_is_charged_at_the_mean(tmp_path):
    store = Store(tmp_path / "data")
    frame = funding_frame("2020-01-05", 400, 0.0001)
    store.write("funding/x", frame, [EVENT_TIME])
    index = pd.date_range("2019-12-30", periods=40, freq="D", tz="UTC")
    filled = swarm_long.filled_funding(store, "funding/x", index)
    assert filled[0] == pytest.approx(0.0003)  # before 2020-01-05: the mean of the 3 daily payments
    assert filled[-1] == pytest.approx(0.0003)
    assert not np.isnan(filled).any()


def test_rows_cover_the_three_windows_with_hourly_paths(rows):
    assert [r.swarm for r in rows] == [
        "crypto swarm (3 members)",
        "crypto swarm (3 members)",
        "full swarm (4 members)",
    ]
    assert rows[1].returns.index.min() < rows[0].returns.index.min()
    for row in rows:
        assert len(row.paths.daily) == len(row.returns)
        assert row.returns.index.max() < swarm_long.HOLDOUT_START
        prop.check_paths(row.paths, row.swarm)
    assert rows[2].paths.funding.sum() < rows[0].paths.funding.sum() * 2  # a share of the crypto legs


def test_tables_have_one_row_per_window_and_size_and_one_per_start_year(rows):
    table = swarm_long.weak_quartile_rows(rows[:1])
    assert len(table) == len(swarm_long.SIZES)
    assert all(len(r) == 9 for r in table)
    years = swarm_long.by_start_year(rows[1], 0.75)
    assert sum(r[1] for r in years) > 0
    assert all(0.0 <= r[2] <= 1.0 and 0.0 <= r[3] <= 1.0 for r in years)
    assert len(swarm_long.figures(rows[0].returns)) == 3


def test_report_end_to_end(store, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(swarm_long, "START_SHORT", SHORT)
    monkeypatch.setattr(swarm_long, "START_LONG", LONG)
    out = tmp_path / "l.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "swarm-long", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in (
        "# The swarm on a longer history",
        "## Weak quartile",
        "## By the year an attempt starts",
    ):
        assert heading in text
    assert swarm_long.swarm_long_report(store, argparse.Namespace()).startswith("# The swarm")
