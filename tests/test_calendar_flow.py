"""Calendar and flow schedules: the windows, the one-hour decision lag, activity figures and the report."""

import argparse

import numpy as np
import pandas as pd
import pytest
from test_ict_revisit import hourly

from lab.data.store import EVENT_TIME, Store
from lab.research import calendar_flow as cf
from lab.research.ict_revisit import SOURCE, SYMBOLS


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = Store(tmp_path_factory.mktemp("cal") / "data")
    for i, symbol in enumerate(SYMBOLS.values(), start=1):
        root.write(SOURCE.format(symbol), hourly(days=900, seed=i, start="2017-09-01"), [EVENT_TIME])
    return root


def test_there_are_twelve_rules_in_trial_order():
    found = cf.rules()
    assert len(found) == 12
    assert [r.coin for r in found[:6]] == ["BTC"] * 6
    assert [r.schedule for r in found[6:]] == list(cf.SCHEDULES)
    assert cf.N_TRIALS - cf.FIRST_TRIAL + 1 == 12


STAMPS = pd.date_range("2024-02-26", periods=24 * 10, freq="h", tz="UTC")  # Mon 26 Feb to Wed 6 Mar
WINDOW_CASES = [
    ("weekend", "2024-03-02 00:00", True),
    ("weekend", "2024-03-01 23:00", False),
    ("weekend", "2024-03-04 00:00", False),
    ("turn of month", "2024-02-28 00:00", True),
    ("turn of month", "2024-02-29 23:00", True),
    ("turn of month", "2024-03-01 12:00", True),
    ("turn of month", "2024-02-27 23:00", False),
    ("turn of month", "2024-03-02 00:00", False),
    ("US session", "2024-02-27 13:00", True),
    ("US session", "2024-02-27 20:00", True),
    ("US session", "2024-02-27 21:00", False),
    ("US session", "2024-03-02 15:00", False),  # Saturday
    ("Asia session", "2024-02-27 07:00", True),
    ("Asia session", "2024-02-27 08:00", False),
    ("before funding", "2024-02-27 06:00", True),
    ("before funding", "2024-02-27 23:00", True),
    ("before funding", "2024-02-27 08:00", False),
    ("after funding", "2024-02-27 08:00", True),
    ("after funding", "2024-02-27 17:00", True),
    ("after funding", "2024-02-27 18:00", False),
]


@pytest.mark.parametrize(
    ("schedule", "stamp", "expected"), WINDOW_CASES, ids=[f"{s}@{t}" for s, t, _ in WINDOW_CASES]
)
def test_each_window_is_the_one_the_pre_registration_names(schedule, stamp, expected):
    held = pd.Series(cf.in_window(STAMPS, schedule), index=STAMPS)
    assert bool(held[pd.Timestamp(stamp, tz="UTC")]) is expected


def test_the_funding_windows_do_not_overlap_and_cover_two_hours_each():
    before = cf.in_window(STAMPS, "before funding")
    after = cf.in_window(STAMPS, "after funding")
    assert not (before & after).any()
    assert before.sum() == after.sum() == 6 * 10


def test_the_position_is_decided_one_bar_ahead_of_the_window():
    bars = pd.DataFrame({EVENT_TIME: pd.date_range("2024-01-05 20:00", periods=8, freq="h", tz="UTC")})  # Fri
    pos = cf.position(bars, "weekend")
    # the bar closing at 23:00 Friday decides to be long for the 00:00 Saturday bar
    assert pos.tolist() == [0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, 1.0]


def test_run_rule_reports_costs_in_the_right_order_and_the_break_even(store):
    bars = cf.coin_bars(store, "BTC", "1h")
    out = cf.run_rule(cf.Rule("BTC weekend", "weekend", "BTC"), bars)
    assert out.daily.index.min() >= cf.START
    assert out.maker.sum() > out.daily.sum() > out.dear.sum()
    assert out.gross_daily.sum() > out.maker.sum()
    assert 45 < out.round_trips_per_year < 60  # one round trip a week
    even = cf.break_even(out)
    assert np.isfinite(even)
    flat = out._replace(gross_daily=out.daily)  # no cost paid at all
    assert np.isnan(cf.break_even(flat))


def test_the_report_runs_end_to_end(store):
    text = cf.calendar_flow_report(store, argparse.Namespace())
    assert text.startswith("# Calendar and flow regularities")
    assert "ETH after funding" in text
    assert "## Sharpe by calendar year" in text
    assert ("rules join" in text) or ("None of the 12 rules joins" in text)
