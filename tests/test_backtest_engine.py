"""Backtest engine timing, costs and funding; baseline strategies; the report."""

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import random_bars

from lab.backtest import baseline, cli, engine
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError, LookAheadError


def small_bars():
    event = utc(pd.date_range("2026-01-01T00:00Z", periods=3, freq="4h"))
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + pd.Timedelta("4h"),
            "open": [100.0, 105.0, 115.0],
            "high": [111.0, 111.0, 122.0],
            "low": [99.0, 104.0, 114.0],
            "close": [110.0, 110.0, 121.0],
        }
    )


def test_position_is_filled_at_the_next_open():
    bars = small_bars()
    result = engine.backtest(bars, pd.Series([1.0, 1.0, 0.0]), engine.Costs(0, 0))
    # Bar 0: no position yet. Bar 1: bought at its open 105, closes 110. Bar 2: carried, so it
    # earns the gap 110 -> 115 and then 115 -> 121 (the exit decided at bar 2's close comes after).
    assert result.returns.tolist() == pytest.approx([0.0, 110 / 105 - 1, (115 / 110 - 1) + (121 / 115 - 1)])
    assert result.trades == 1
    assert result.turnover == 1.0
    assert result.exposure == pytest.approx(2 / 3)
    assert result.returns.index.tolist() == bars[EVENT_TIME].tolist()


def test_costs_and_shorts_and_funding():
    bars = small_bars()
    flat = engine.backtest(bars, pd.Series([0.0] * 3), engine.Costs(5, 5))
    assert flat.returns.tolist() == [0.0, 0.0, 0.0]
    assert flat.trades == 0
    short = engine.backtest(bars, pd.Series([-1.0, -1.0, -1.0]), engine.Costs(5, 5))
    assert short.returns.iloc[1] == pytest.approx(-(110 / 105 - 1) - 10e-4)
    funding = pd.Series([0.0, 0.001, 0.001])
    free = engine.backtest(bars, pd.Series([1.0] * 3), engine.Costs(0, 0))
    paid = engine.backtest(bars, pd.Series([1.0] * 3), engine.Costs(0, 0), funding)
    assert (free.returns - paid.returns).tolist() == pytest.approx([0.0, 0.001, 0.001])
    receive = engine.backtest(bars, pd.Series([-1.0] * 3), engine.Costs(0, 0), funding)
    lost = engine.backtest(bars, pd.Series([-1.0] * 3), engine.Costs(0, 0))
    assert (receive.returns - lost.returns).tolist() == pytest.approx([0.0, 0.001, 0.001])


def test_position_validation():
    bars = small_bars()
    with pytest.raises(DataError, match="indexed like"):
        engine.backtest(bars, pd.Series([1.0, 1.0]), engine.Costs())
    with pytest.raises(DataError, match="non-finite"):
        engine.backtest(bars, pd.Series([1.0, np.nan, 0.0]), engine.Costs())
    with pytest.raises(DataError, match="maximum leverage"):
        engine.backtest(bars, pd.Series([1.0, 2.0, 0.0]), engine.Costs())


def test_assert_causal_catches_peeking():
    bars = random_bars(400)

    def honest(b):
        return np.sign(b["close"].diff()).fillna(0.0)

    def peeking(b):
        return np.sign(b["close"].shift(-1) - b["close"]).fillna(0.0)

    engine.assert_causal(honest, bars)
    with pytest.raises(LookAheadError, match="depend on later bars"):
        engine.assert_causal(peeking, bars)


def test_fold_win_share():
    better = pd.Series([0.01, 0.02, 0.01, 0.03] * 10)
    worse = pd.Series([0.0, -0.01, 0.01, -0.02] * 10)
    assert engine.fold_win_share(better, worse, 4) == 1.0
    assert engine.fold_win_share(worse, better, 4) == 0.0


def test_signal_hold():
    signal = pd.Series([0, 1, 0, 0, 0, -1, 0, 1, 1, 0])
    assert baseline.signal_hold(signal, 3).tolist() == [0, 1, 1, 1, 0, -1, -1, 1, 1, 1]
    assert baseline.signal_hold(signal, 1).tolist() == signal.astype(float).tolist()
    with pytest.raises(DataError, match="at least one bar"):
        baseline.signal_hold(signal, 0)


def test_periods_per_year():
    assert baseline.periods_per_year(random_bars(50, freq="1h")) == pytest.approx(8760)
    assert baseline.periods_per_year(random_bars(50, freq="4h")) == pytest.approx(2190)


def test_run_variants_counts_every_trial():
    bars = random_bars(1200, freq="4h")
    rows, pbo_result, matrix = baseline.run_variants(bars, engine.Costs(), scan_trials=135)
    assert matrix.shape == (1200, 27)
    assert len(rows) == 28
    assert rows[-1].name == "buy and hold"
    assert rows[-1].dsr == rows[-1].psr  # buy and hold is a single trial, so nothing to deflate
    deflated = [r for r in rows[:-1] if r.psr > 0.5]
    assert all(r.dsr < r.psr for r in deflated)
    assert pbo_result.splits == 12870


def make_args(research_store, tmp_path, *extra):
    out = tmp_path / "baseline.md"
    code = lab(
        tmp_path, "backtest", "--data-dir", str(research_store.root), "baseline", "--out", str(out), *extra
    )
    assert code == EXIT_OK
    return out.read_text(encoding="utf-8")


def test_baseline_report(research_store, tmp_path, capsys):
    text = make_args(research_store, tmp_path)
    assert "wrote" in capsys.readouterr().out
    assert text.startswith("# Baseline backtest")
    assert "Training data only" in text
    assert "buy and hold" in text
    assert "Deflated Sharpe counts 135 timeframe-scan tests plus the 27 variants" in text
    assert "No variant has a Deflated Sharpe above 0.95" in text


def test_baseline_report_with_a_survivor(research_store, tmp_path, monkeypatch):
    def fake(*_args):
        row = baseline.Row("bos hold=4", 1.2, 0.99, 0.97, 0.2, 100, 0.75, 500.0)
        held = baseline.Row("buy and hold", 0.9, 0.9, 0.9, 0.8, 1, 0.0, 900.0)
        return [row, held], baseline.Pbo(0.1, 70, 1.0), None

    monkeypatch.setattr(cli.baseline, "run_variants", fake)
    text = make_args(research_store, tmp_path, "--fee-bps", "1", "--slippage-bps", "1")
    assert "1 variant(s) have a Deflated Sharpe above 0.95: bos hold=4" in text
    assert "1 bps fee plus 1 bps slippage" in text


def test_baseline_default_output_location(research_store, tmp_path):
    code = lab(tmp_path, "backtest", "--data-dir", str(research_store.root), "baseline")
    assert code == EXIT_OK
    assert (tmp_path / "docs" / "research" / "results" / "baseline-backtest.md").exists()


def test_resizing_is_not_a_trade_and_a_funding_series_that_lines_up_with_nothing_is_refused():
    bars = random_bars(200)
    wobble = pd.Series(
        [1.0, 0.99] * 100
    )  # a 1% resize every bar: 199 position changes, one real trade (the entry)
    assert engine.backtest(bars, wobble, engine.Costs(0, 0)).trades == 1
    flips = pd.Series(([1.0] * 10 + [0.0] * 10) * 10)
    assert engine.backtest(bars, flips, engine.Costs(0, 0)).trades == 20  # ten entries and ten exits
    keyed_by_time = pd.Series(0.001, index=pd.DatetimeIndex(bars[EVENT_TIME]))
    with pytest.raises(DataError, match="funding is indexed differently"):
        engine.backtest(bars, flips, engine.Costs(0, 0), funding=keyed_by_time)
    aligned = pd.Series(0.001, index=bars.index)
    assert (
        engine.backtest(bars, flips, engine.Costs(0, 0), funding=aligned).returns.sum()
        < engine.backtest(bars, flips, engine.Costs(0, 0)).returns.sum()
    )


def test_a_sparse_look_ahead_is_caught_by_the_many_cuts():
    bars = random_bars(4000)

    def peeks(frame):
        close = frame["close"].reset_index(drop=True)
        ahead = close.shift(-3) / close - 1.0  # NaN at the end of a truncated series
        return pd.Series(np.where(ahead.fillna(0.0) > 0.03, 1.0, 0.0))  # fires on a few percent of bars

    assert (random_bars(4000)["close"].pct_change(3).shift(-3) > 0.03).mean() < 0.2
    with pytest.raises(LookAheadError):
        engine.assert_causal(peeks, bars)
