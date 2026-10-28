"""The altcoin forward test: waiting note, progress note, decision, and the pre-registered test."""

import argparse

import pandas as pd
import pytest
from test_altcoins import prices

from lab.data.store import EVENT_TIME, Store
from lab.research import altcoins
from lab.research import altcoins_forward as af
from lab.research.portfolio import CANDIDATE


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = Store(tmp_path_factory.mktemp("alt") / "data")
    for i, dataset in enumerate(altcoins.COIN_DATASETS.values(), start=1):
        root.write(dataset, prices(1500, seed=i), [EVENT_TIME])
    return root


def at(monkeypatch, day):
    monkeypatch.setattr(af, "FORWARD_START", pd.Timestamp(day, tz="UTC"))


def test_with_no_forward_days_the_report_waits(store):
    text = af.altcoins_forward_report(store, argparse.Namespace())
    assert "Too few days: 0 forward days" in text
    assert "Deflated Sharpe at 5 trials" in text


def test_a_short_window_is_a_progress_note_and_a_long_one_decides(store, monkeypatch):
    frame, last = af.forward_frame(store)
    assert frame.empty
    assert last >= pd.Timestamp("2021-01-01", tz="UTC")
    dev = af.development_rows(store)
    last_day = pd.Timestamp("2022-01-31", tz="UTC")
    at(monkeypatch, "2021-11-15")  # about 80 forward days
    short, _ = af.forward_frame(store)
    assert af.MIN_DAYS <= len(short) < af.DECISION_DAYS
    assert "progress note" in af.forward_text(short, last_day, dev)
    at(monkeypatch, "2021-06-01")  # more than 120 forward days
    long, _ = af.forward_frame(store)
    text = af.forward_text(long, last_day, dev)
    assert len(long) >= af.DECISION_DAYS
    assert "forward days: " in text
    assert text.count("is supported") + text.count("is not supported") == len(af.AGENTS)


def test_supported_needs_positive_sharpe_smaller_drawdown_and_a_higher_sharpe():
    index = pd.date_range("2026-10-01", periods=200, tz="UTC")
    rise = pd.Series(0.001 + 0.0005 * (pd.Series(range(200)) % 2 * 2 - 1).to_numpy(), index=index)
    flat = rise * 0.0
    worse = pd.DataFrame({CANDIDATE: rise, "four-coin": rise * 0.5, "xrp-sol-trend": -rise})
    assert not af.supported(worse, "four-coin")  # lower Sharpe than the candidate? equal Sharpe is not above
    assert not af.supported(worse, "xrp-sol-trend")  # negative Sharpe
    noisy = rise.copy()
    noisy.iloc[::7] = -0.02
    better = pd.DataFrame({CANDIDATE: noisy, "four-coin": rise, "xrp-sol-trend": flat})
    assert af.supported(better, "four-coin")
    assert af.sharpe_of(flat) == 0.0
