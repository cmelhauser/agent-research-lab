"""The forward test of swarm-complement: measurements, the report states and the end-to-end command."""

import pandas as pd
import pytest
from conftest import lab
from fakes import random_bars
from test_gate import agents, features

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import complement_forward as cf
from lab.research import gate


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(gate, "EVAL_START", pd.Timestamp("2020-06-01", tz="UTC"))
    monkeypatch.setattr(gate, "REFIT", 40)
    monkeypatch.setattr(cf, "FORWARD_START", pd.Timestamp("2021-06-01", tz="UTC"))


def test_measure_waits_for_days_after_the_start_and_reports_the_four_numbers():
    returns = agents(1000)
    state = features(returns)
    mine = returns["alpha"] * 0.5
    result = cf.measure(returns, state, mine)
    assert result is not None
    assert result.days > 100
    assert 0.0 <= result.max_corr <= 1.0
    assert result.down_days >= 0
    early = returns[returns.index < pd.Timestamp("2021-01-01", tz="UTC")]
    assert cf.measure(early, state.reindex(early.index), mine) is None


def forward(**changes):
    base = cf.Forward(150, 0.2, 0.1, 1.0, 0.4, 50, 0.5)
    return base._replace(**changes)


def test_the_text_has_every_state():
    day = pd.Timestamp("2026-09-30", tz="UTC")
    assert "Too few days: 0" in cf.forward_text(None, day)
    assert "Too few days: 30" in cf.forward_text(forward(days=30), day)
    assert "progress note" in cf.forward_text(forward(days=90), day)
    assert "confirmed as a complement" in cf.forward_text(forward(), day)
    assert "not confirmed" in cf.forward_text(forward(delta_sharpe=0.05), day)
    assert "not confirmed" in cf.forward_text(forward(max_corr=0.7), day)
    untested = cf.forward_text(forward(down_days=10), day)
    assert "untested" in untested
    assert "not confirmed" in untested  # an untested condition is not a pass


def test_the_report_runs_the_frozen_strategy_on_stored_bars(tmp_path, capsys, monkeypatch):
    store = Store(tmp_path / "data")
    store.write(
        "binance/spot/klines/BTCUSDT/1h", random_bars(24 * 120, start="2026-05-01T00:00Z"), [EVENT_TIME]
    )
    returns = agents(1000)
    state = features(returns)
    monkeypatch.setattr(cf, "load", lambda _s, holdout=False: (returns, state))
    out = tmp_path / "f.md"
    assert (
        lab(tmp_path, "research", "--data-dir", str(store.root), "complement-forward", "--out", str(out))
        == EXIT_OK
    )
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "# swarm-complement going forward" in text
