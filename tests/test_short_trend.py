"""The short-side trend rule: the rule, funding, intraday worst, the report and the one-shot holdout."""

import argparse

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_prop import hourly_frame

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import short_trend

EXIT_ERROR = 2


def funding_frame(start: str, n_days: int, rate: float, symbol: str = "BTCUSDT") -> pd.DataFrame:
    times = pd.date_range(start, periods=n_days * 3, freq="8h", tz="UTC")
    return pd.DataFrame(
        {EVENT_TIME: times, AVAILABLE_AT: times, "symbol": symbol, "funding_rate": rate, "interval_hours": 8}
    )


def test_the_short_rule_is_the_mirror_of_the_long_rule_around_half():
    close = pd.Series(np.linspace(100, 300, 400))
    long, short = short_trend.long_rule(close), short_trend.short_rule(close)
    assert long.iloc[-1] > 0
    assert short.iloc[-1] == pytest.approx(long.iloc[-1])  # every average says up: identical
    falling = pd.Series(np.linspace(300, 100, 400))
    assert short_trend.long_rule(falling).iloc[-1] == 0.0
    assert short_trend.short_rule(falling).iloc[-1] < 0


def test_daily_funding_sums_the_days_rates_and_longs_pay_while_shorts_receive():
    frame = funding_frame("2024-01-01", 3, 0.0001)
    daily = short_trend.daily_funding(frame)
    assert daily.iloc[0] == pytest.approx(0.0003)
    bars = prices(300, seed=1)
    bars[EVENT_TIME] = pd.date_range("2023-06-01", periods=300, freq="D", tz="UTC")
    funding = funding_frame("2023-06-01", 300, 0.001)
    legs = short_trend.coin_legs(bars, funding, Costs(0.0, 0.0)).legs
    long_held, short_held = legs[short_trend.CANDIDATE].held, legs[short_trend.SHORT].held
    assert (long_held >= 0).all()
    assert (short_held < 0).any()
    # On a day held short, funding is received: the short's return is higher than the mirrored long's
    day = short_held[short_held < 0].index[0]
    assert legs[short_trend.SHORT].returns[day] > -legs[short_trend.CANDIDATE].returns[day] - 0.003


def world(tmp_path, n=1900, hourly=False):
    store = Store(tmp_path / "data")
    frames, funding = {}, {}
    for i, (coin, dataset, fund) in enumerate(short_trend.COINS, start=1):
        frame = prices(n, seed=i, drift=0.0006)
        frame[EVENT_TIME] = pd.date_range("2019-06-01", periods=n, freq="D", tz="UTC")
        frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
        store.write(dataset, frame, [EVENT_TIME])
        store.write(fund, funding_frame("2019-06-01", n, 0.0001, fund.rsplit("/", 1)[1]), [EVENT_TIME])
        frames[coin], funding[coin] = frame, store.read(fund)
    if hourly:
        for dataset in short_trend.HOURLY.values():
            store.write(dataset, hourly_frame("2019-06-01", n, -0.03), [EVENT_TIME])
    return store, frames, funding


def test_build_gives_both_strategies_on_common_dates_from_the_start(tmp_path):
    _store, frames, funding = world(tmp_path)
    built = short_trend.build(frames, funding, Costs(5.0, 5.0))
    combined = built["combined"]
    assert set(combined) == {short_trend.CANDIDATE, short_trend.SHORT}
    assert combined[short_trend.SHORT].returns.index.min() >= short_trend.START
    assert combined[short_trend.SHORT].returns.index.equals(combined[short_trend.CANDIDATE].returns.index)
    totals = short_trend.funding_totals(built["coins"], funding)
    assert totals[short_trend.CANDIDATE] > 0  # a long-only strategy pays positive funding


def test_worst_intraday_is_sign_aware_and_falls_back_without_hourly_data(tmp_path):
    store, frames, funding = world(tmp_path, n=400, hourly=True)
    built = short_trend.build(frames, funding, Costs(5.0, 5.0))
    index = built["combined"][short_trend.SHORT].returns.index
    worst = short_trend.worst_intraday(store, built["coins"], short_trend.CANDIDATE, index)
    assert np.nanmin(worst) < 0  # a long is hurt by the midday dip
    paths = short_trend.paths_for(store, built, short_trend.SHORT)
    assert len(paths.daily) == len(index)
    plain, _frames, _funding = world(tmp_path / "plain", n=400)
    assert np.isnan(short_trend.worst_intraday(plain, built["coins"], short_trend.SHORT, index)).all()


def test_not_worse_treats_nan_as_worse():
    assert short_trend.not_worse(0.5, 0.5)
    assert not short_trend.not_worse(float("nan"), 0.5)
    assert not short_trend.not_worse(0.5, float("nan"))


def test_decision_text_names_both_outcomes():
    sub = [short_trend.SubFamily("a", 0.5, 0.5, 10.0), short_trend.SubFamily("b", 0.6, 0.6, 10.0)]
    good = argparse.Namespace(dsr=0.9, drawdown_ok=True)
    assert "earns a place" in short_trend.decision_text(good, sub)
    bad = argparse.Namespace(dsr=0.1, drawdown_ok=True)
    assert "does not earn a place" in short_trend.decision_text(bad, sub)


def test_report_end_to_end(tmp_path, capsys, monkeypatch):
    store, _frames, _funding = world(tmp_path)
    few = short_trend.decision_family()[:3]
    monkeypatch.setattr(short_trend, "decision_family", lambda: few)
    out = tmp_path / "s.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "short-trend", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## Challenge simulator, decision sub-family" in text
    assert "## Funding paid" in text
    assert short_trend.short_trend_report(store, argparse.Namespace()).startswith("# Short-side trend rule")


def test_the_holdout_runs_once(tmp_path, capsys, monkeypatch):
    store, _frames, _funding = world(tmp_path, n=2500)
    few = short_trend.decision_family()[:3]
    monkeypatch.setattr(short_trend, "decision_family", lambda: few)
    assert lab(tmp_path, "research", "short-trend-holdout") == EXIT_ERROR
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "short-trend-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, 1}
    capsys.readouterr()
    assert (tmp_path / short_trend.RESULTS).exists()
    text = (tmp_path / short_trend.RESULTS).read_text(encoding="utf-8")
    assert "Confirmed" in text or "Not confirmed" in text
    assert lab(tmp_path, "research", "short-trend-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
    result = short_trend.holdout_test(store, pd.Timestamp("2024-06-01", tz="UTC"))
    both = result._replace(confirmed=True)
    assert "Confirmed" in short_trend.holdout_text(both)
