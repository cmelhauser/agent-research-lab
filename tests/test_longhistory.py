"""The long-history transfer test: signals, agents, prices, the transfer rule and the report (synthetic)."""

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from conftest import lab

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import gate, longhistory, variants


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "TREES", 4)


def series(seed=0, drift=0.0004, n=700):
    rng = np.random.default_rng(seed)
    return pd.Series(100 * np.exp(np.cumsum(rng.normal(drift, 0.01, n))))


def write_prices(store, n=5200):
    days = pd.bdate_range("2006-02-06", periods=n, tz="UTC")
    for i, ticker in enumerate(longhistory.TICKERS):
        close = series(seed=i, n=n).to_numpy()
        frame = pd.DataFrame(
            {
                EVENT_TIME: days,
                AVAILABLE_AT: days + pd.Timedelta(days=1),
                "symbol": ticker,
                "adjclose": close,
                "close": close,
                "dividend": 0.0,
            }
        )
        store.write(f"yahoo/daily/{ticker}", frame, ["symbol", EVENT_TIME])


def test_signals_are_long_or_flat_and_follow_their_windows():
    close = pd.Series(np.concatenate([np.linspace(100, 200, 300), np.linspace(200, 100, 300)]))
    for rule in longhistory.RULES:
        out = longhistory.signal(close, rule)
        assert set(out.unique()) <= {0.0, 1.0}
    assert longhistory.signal(close, "sma100").iloc[250] == 1.0
    assert longhistory.signal(close, "sma100").iloc[-1] == 0.0
    assert longhistory.signal(close, "mom252").iloc[100] == 0.0  # not enough history yet


def test_an_agent_is_flat_until_it_has_history_and_pays_for_trades():
    close = series(n=600)
    out = longhistory.agent_return(close, "sma200")
    assert out.iloc[:199].abs().sum() == 0.0  # the first 200-day mean exists at bar 199
    free = longhistory.agent_return(close, "sma200").sum()
    costly = close.pct_change().fillna(0).abs().sum()  # a sanity bound only
    assert free < costly
    assert out.notna().all()


def test_prices_are_common_days_before_the_holdout(tmp_path):
    store = Store(tmp_path / "data")
    write_prices(store)
    frame = longhistory.prices(store)
    assert list(frame.columns) == list(longhistory.TICKERS)
    assert frame.index.max() < longhistory.HOLDOUT_START
    assert frame.notna().all().all()
    agents = longhistory.agents_frame(frame)
    assert agents.shape[1] == len(longhistory.TICKERS) * len(longhistory.RULES)
    assert len(agents) == len(frame) - longhistory.TRADING_DAYS


def test_stats_handle_a_flat_series():
    flat = pd.Series(0.0, index=pd.RangeIndex(50))
    assert longhistory.stats(flat).sharpe == 0.0
    moving = pd.Series(np.random.default_rng(1).normal(0.001, 0.01, 500))
    assert longhistory.stats(moving).sharpe > 0
    assert longhistory.stats(moving).drawdown >= 0


def judged(vol_ratio=0.8, drawdown_ok=True, p_better=0.5):
    return SimpleNamespace(
        vol_ratio=vol_ratio, verdict=SimpleNamespace(drawdown_ok=drawdown_ok, p_better=p_better)
    )


def test_the_transfer_rule_differs_for_the_gate_and_for_parity():
    rng = np.random.default_rng(2)
    frame = pd.DataFrame(
        {
            longhistory.BASE: rng.normal(0.0004, 0.01, 800),
            longhistory.GATE: rng.normal(0.0008, 0.006, 800),
            longhistory.PARITY: rng.normal(0.0001, 0.005, 800),
        }
    )
    assert longhistory.transfers(longhistory.GATE, longhistory.BASE, frame, judged())
    assert not longhistory.transfers(longhistory.GATE, longhistory.BASE, frame, judged(vol_ratio=0.95))
    assert not longhistory.transfers(longhistory.GATE, longhistory.BASE, frame, judged(drawdown_ok=False))
    assert not longhistory.transfers(longhistory.GATE, longhistory.BASE, frame, judged(p_better=0.2))
    worse = frame.assign(**{longhistory.GATE: frame[longhistory.BASE] * 0.5 - 0.0005})
    assert not longhistory.transfers(longhistory.GATE, longhistory.BASE, worse, judged())  # a lower Sharpe
    assert longhistory.transfers(longhistory.PARITY, longhistory.BASE, worse, judged())  # parity may have one


def test_the_report_runs_end_to_end(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(gate, "REFIT", 60)
    monkeypatch.setattr(variants, "REFIT", 60)
    store = Store(tmp_path / "data")
    write_prices(store)
    out = tmp_path / "l.md"
    assert (
        lab(tmp_path, "research", "--data-dir", str(store.root), "longhistory", "--out", str(out)) == EXIT_OK
    )
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("# Long-history transfer test", "## The candidates against", "## By sub-period"):
        assert heading in text
    assert "Transfers" in text or "Neither candidate" in text
    assert longhistory.longhistory_report(store, argparse.Namespace()).startswith("# Long-history")
