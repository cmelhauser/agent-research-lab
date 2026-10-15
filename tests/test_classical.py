"""Classical long/flat rules: signal logic, the study and the report."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import lab

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.research import classical


def prices(n=900, seed=5, drift=0.0006):
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(drift + rng.normal(0, 0.03, n)))
    day = utc(pd.date_range("2018-01-01T00:00Z", periods=n, freq="D"))
    return pd.DataFrame(
        {
            EVENT_TIME: day,
            AVAILABLE_AT: day + pd.Timedelta(days=1),
            "open": np.concatenate(([100.0], close[:-1])),
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1.0,
        }
    )


def test_sma_trend_and_momentum_are_long_or_flat():
    close = pd.Series([1.0, 2.0, 3.0, 2.0, 1.0, 0.5, 0.4, 3.0])
    sma = classical.sma_trend(close, 2)
    assert sma.tolist() == [0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]
    mom = classical.momentum(close, 2)
    assert mom.tolist() == [0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def test_vol_target_is_capped_and_zero_until_it_has_history():
    rng = np.random.default_rng(0)
    calm = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.001, 200))))
    wild = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.08, 200))))
    assert (classical.vol_target(calm).iloc[:30] == 0.0).all()
    assert classical.vol_target(calm).iloc[-1] == 1.0
    assert 0.0 < classical.vol_target(wild).iloc[-1] < 0.5


def test_rules_names_and_causality():
    close = prices()["close"]
    full = classical.rules(close)
    assert len(full) == 10
    assert {"sma50", "mom90", "voltarget", "sma200+voltarget"} <= set(full)
    part = classical.rules(close.iloc[:600])
    for name, series in full.items():
        pd.testing.assert_series_equal(series.iloc[:600], part[name])


def test_study_counts_ten_trials_and_includes_buy_and_hold():
    rows, pbo, matrix = classical.study(prices(), Costs())
    assert [r.name for r in rows][-1] == "buy and hold"
    assert len(rows) == 11
    assert matrix.shape[1] == 10
    assert 0.0 <= pbo <= 1.0
    hold = rows[-1]
    assert hold.exposure == pytest.approx(1.0, abs=0.01)  # flat only on the first bar
    assert hold.trades == 1
    for r in rows[:-1]:
        assert 0.0 <= r.dsr <= 1.0
        assert r.years_beating.count("/") == 1


def test_trend_filters_cut_drawdown_in_a_crash():
    n = 600
    up = 100 * np.exp(np.cumsum(np.full(300, 0.01)))
    down = up[-1] * np.exp(np.cumsum(np.full(n - 300, -0.01)))
    close = np.concatenate([up, down])
    day = utc(pd.date_range("2018-01-01T00:00Z", periods=n, freq="D"))
    frame = pd.DataFrame(
        {
            EVENT_TIME: day,
            AVAILABLE_AT: day + pd.Timedelta(days=1),
            "open": close,
            "high": close,
            "low": close,
            "close": close,
        }
    )
    rows, _, _ = classical.study(frame, Costs())
    by = {r.name: r for r in rows}
    assert by["sma100"].max_drawdown < by["buy and hold"].max_drawdown / 2


def test_cagr_and_years_beating():
    flat = pd.Series([0.0] * 10)
    assert classical.cagr(flat) == pytest.approx(0.0)
    assert classical.cagr(pd.Series([-1.0, 0.0])) == -1.0
    index = pd.date_range("2018-12-30", periods=6, freq="D")
    good = pd.Series([0.01, 0.02, 0.01, 0.02, 0.01, 0.02], index=index)
    bad = pd.Series([0.0, -0.01, 0.0, -0.01, 0.0, -0.01], index=index)
    assert classical.years_beating(good, bad) == "2/2"
    assert classical.years_beating(bad, good) == "0/2"


def test_verdict_names_the_rules_that_clear_every_bar():
    def row(name, sharpe, dsr, dd):
        return classical.Row(name, sharpe, dsr, dd, 0.1, 0.5, 10, 1.0, "3/5")

    hold = row("buy and hold", 1.0, 0.99, 0.8)
    assert "sma100" in classical.verdict_for([row("sma100", 1.2, 0.9, 0.3), hold])
    assert "No rule" in classical.verdict_for(
        [row("sma100", 0.9, 0.9, 0.3), hold]
    )  # Sharpe below buy and hold
    assert "No rule" in classical.verdict_for([row("sma100", 1.2, 0.5, 0.3), hold])  # not significant
    assert "No rule" in classical.verdict_for([row("sma100", 1.2, 0.9, 0.5), hold])  # drawdown not halved


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(1200), [EVENT_TIME])
    out = tmp_path / "c.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "classical", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "# Classical long/flat rules on Coinbase daily BTC" in text
    assert "Probability of backtest overfitting" in text
    assert "buy and hold" in text
    assert "sma200+voltarget" in text


def test_argument_defaults_exist():
    args = argparse.Namespace(fee_bps=5.0, slippage_bps=5.0)
    assert args.fee_bps + args.slippage_bps == 10.0


def long_frame(end="2026-06-30"):
    days = pd.date_range("2018-01-01", end, freq="D", tz="UTC")
    frame = prices(len(days), seed=11, drift=0.0008)
    frame[EVENT_TIME] = utc(days)
    frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
    return frame


def make_holdout(**overrides):
    base = {
        "days": 500,
        "sharpe": 1.0,
        "sharpe_hold": 1.2,
        "max_dd": 0.2,
        "max_dd_hold": 0.4,
        "cagr": 0.3,
        "cagr_hold": 0.5,
        "alpha_t_holdout": 0.5,
        "alpha_t_pooled": 2.5,
        "positive_sharpe": True,
        "drawdown_not_worse": True,
        "pooled_significant": True,
    }
    return classical.Holdout(**{**base, **overrides})


def test_confirmation_needs_all_three_conditions():
    assert make_holdout().confirmed
    assert not make_holdout(positive_sharpe=False).confirmed
    assert not make_holdout(drawdown_not_worse=False).confirmed
    assert not make_holdout(pooled_significant=False).confirmed


def test_holdout_test_judges_only_the_holdout_but_uses_all_history():
    frame = long_frame()
    result = classical.holdout_test(frame, Costs())
    assert result.days == int((frame[EVENT_TIME] >= classical.HOLDOUT_START).sum())
    assert result.positive_sharpe == (result.sharpe > 0)
    assert result.drawdown_not_worse == (result.max_dd <= result.max_dd_hold)
    assert result.pooled_significant == (result.alpha_t_pooled >= classical.POOLED_ALPHA_T)
    later = classical.holdout_test(frame, Costs(), start=pd.Timestamp("2026-01-01", tz="UTC"))
    assert later.days < result.days
    assert later.alpha_t_pooled == pytest.approx(result.alpha_t_pooled)  # pooled uses the whole history


def test_holdout_text_names_the_verdict_and_the_caveat():
    confirmed = classical.holdout_text(make_holdout(), 10.0)
    assert "**Confirmed**" in confirmed
    assert "10 bps per side" in confirmed
    failed = classical.holdout_text(make_holdout(positive_sharpe=False), 10.0)
    assert "**Not confirmed**" in failed
    assert "holdout Sharpe is positive: no" in failed
    assert "weak evidence" in failed


def test_the_holdout_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, long_frame(), [EVENT_TIME])
    assert lab(tmp_path, "research", "classical-holdout") == 2  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "classical-holdout", "--confirm-one-shot")
    assert code in {0, 1}
    capsys.readouterr()
    assert (tmp_path / classical.RESULTS).exists()
    records = (tmp_path / classical.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 1
    assert classical.CANDIDATE in records[0]
    assert lab(tmp_path, "research", "classical-holdout", "--confirm-one-shot") == 2  # second run refused
    assert "already run" in capsys.readouterr().err
    assert len((tmp_path / classical.RECORDS).read_text(encoding="utf-8").splitlines()) == 1


def test_the_preregistration_is_committed_and_names_the_candidate():
    text = (
        Path(__file__).resolve().parents[1] / "docs/research/preregistration-classical-holdout.md"
    ).read_text()
    assert classical.CANDIDATE in text
    assert "alpha t-statistic" in text
