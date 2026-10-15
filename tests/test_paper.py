"""Paper trading: simulated broker, once-a-day runner, drift report and command line."""

from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.errors import DataError
from lab.paper import broker, cli, report, runner
from lab.research import classical

NOW = datetime(2026, 3, 1, 0, 20, tzinfo=UTC)
COSTS = (5.0, 5.0)


def closes(n=140, kind="up"):
    steps = np.full(n, 0.004 if kind == "up" else -0.004) + np.random.default_rng(1).normal(0, 0.002, n)
    return 100 * np.exp(np.cumsum(steps))


def daily_frame(last_day: str, close: np.ndarray):
    days = pd.date_range(end=last_day, periods=len(close), freq="D", tz="UTC")
    event = utc(days)
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + pd.Timedelta(days=1),
            "product": "BTC-USD",
            "granularity": 86400,
            "open": np.concatenate(([close[0]], close[:-1])),
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1.0,
        }
    )


def market(frame: pd.DataFrame, price: float):
    """A fake Coinbase serving the frame's candles and a ticker."""

    def route(url, params):
        if url.endswith("/ticker"):
            return {"price": str(price)} if price else {"nope": 1}
        start, end = pd.Timestamp(params["start"]), pd.Timestamp(params["end"])
        inside = frame[(frame[EVENT_TIME] >= start) & (frame[EVENT_TIME] < end)]
        return [
            [int(t.timestamp()), r.low, r.high, r.open, r.close, r.volume]
            for t, r in zip(inside[EVENT_TIME], inside.itertuples(), strict=True)
        ]

    return FakeClient(route)


@pytest.fixture
def world(tmp_path):
    store = Store(tmp_path / "data")
    frame = daily_frame("2026-02-27", closes())  # history ends two days before NOW's date
    store.write(classical.DAILY, frame, ["product", "granularity", EVENT_TIME])
    return tmp_path, store, frame


def with_yesterday(frame, close_value):
    row = daily_frame("2026-02-28", np.append(frame["close"].to_numpy(), close_value)).iloc[[-1]]
    return pd.concat([frame, row], ignore_index=True)


def test_broker_buys_and_sells_with_costs():
    account = broker.Account(10_000.0)
    fill = broker.rebalance(account, 0.5, 100.0, 5.0, 5.0)
    assert fill.side == "buy"
    assert fill.price == pytest.approx(100.05)
    assert account.exposure(100.0) == pytest.approx(0.5, abs=0.001)
    assert account.equity(100.0) < 10_000.0  # costs were paid
    sell = broker.rebalance(account, 0.0, 100.0, 5.0, 5.0)
    assert sell.side == "sell"
    assert sell.price == pytest.approx(99.95)
    assert account.btc == pytest.approx(0.0, abs=1e-9)
    assert account.equity(100.0) < 10_000.0 - 0.0
    assert broker.Account(0.0).exposure(100.0) == 0.0


def test_broker_skips_dust_and_rejects_bad_targets():
    account = broker.Account(10_000.0, 0.0)
    assert broker.rebalance(account, 0.0, 100.0, 5.0, 5.0) is None
    account = broker.Account(5_000.0, 50.0)
    assert broker.rebalance(account, 0.5, 100.0, 5.0, 5.0) is None  # already at the target
    for bad in (-0.1, 1.1):
        with pytest.raises(ValueError, match="between 0 and 1"):
            broker.rebalance(account, bad, 100.0, 5.0, 5.0)


def test_broker_never_sells_more_than_it_holds():
    account = broker.Account(0.0, 1.0)
    broker.rebalance(account, 0.0, 100.0, 0.0, 0.0)
    assert account.btc == 0.0
    assert account.cash == pytest.approx(100.0)


def test_live_price_errors():
    assert runner.live_price(FakeClient(lambda u, p: {"price": "81234.5"})) == 81234.5
    for body in ({"nope": 1}, {"price": "x"}, {"price": "-1"}, ["list"]):
        with pytest.raises(DataError, match="coinbase ticker"):
            runner.live_price(FakeClient(lambda u, p, b=body: b))


def test_first_run_decides_trades_and_logs(world):
    root, store, frame = world
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    result = runner.run_once(root, store, market(full, 150.0), NOW, COSTS)
    assert result.status == "decided"
    assert 0.0 < result.target <= 1.0
    assert result.fill.side == "buy"
    path = runner.folder(root)
    assert runner.load_state(path).last_decision == "2026-03-01"
    assert len(runner.read_log(path, "equity.jsonl")) == 1
    assert len(runner.read_log(path, "trades.jsonl")) == 1
    again = runner.run_once(root, store, market(full, 150.0), NOW + timedelta(hours=3), COSTS)
    assert again.status == "already decided today"
    assert len(runner.read_log(path, "equity.jsonl")) == 1


def test_waits_when_yesterdays_candle_is_missing(world):
    root, store, frame = world  # history ends 2026-02-27; yesterday (02-28) is not in the feed
    result = runner.run_once(root, store, market(frame, 150.0), NOW, COSTS)
    assert result.status == "yesterday's candle is not available yet"
    assert runner.load_state(runner.folder(root)) is None


def test_next_day_exits_when_the_trend_breaks(world):
    root, store, frame = world
    day1 = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    runner.run_once(root, store, market(day1, 150.0), NOW, COSTS)
    crash = with_yesterday(day1, day1["close"].iloc[-1] * 0.3).iloc[:-1]
    crash = pd.concat(
        [
            crash,
            daily_frame("2026-03-01", np.append(day1["close"].to_numpy(), day1["close"].iloc[-1] * 0.3)).iloc[
                [-1]
            ],
        ]
    )
    result = runner.run_once(root, store, market(crash, 40.0), NOW + timedelta(days=1), COSTS)
    assert result.status == "decided"
    assert result.target == 0.0
    assert result.fill.side == "sell"
    assert runner.load_state(runner.folder(root)).btc == pytest.approx(0.0, abs=1e-9)


def test_report_needs_two_days_then_tracks_the_backtest(world):
    root, store, frame = world
    assert "Not enough days" in report.drift_report(root, store, Costs())
    day1 = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    runner.run_once(root, store, market(day1, float(day1["close"].iloc[-1])), NOW, COSTS)
    day2 = pd.concat(
        [
            day1,
            daily_frame(
                "2026-03-01", np.append(day1["close"].to_numpy(), day1["close"].iloc[-1] * 1.01)
            ).iloc[[-1]],
        ]
    )
    runner.run_once(root, store, market(day2, float(day2["close"].iloc[-1])), NOW + timedelta(days=1), COSTS)
    text = report.drift_report(root, store, Costs(5.0, 5.0))
    assert "Started 2026-03-01" in text
    assert "days logged | 2" in text
    assert "tracking the backtest" in text


def test_report_flags_drift(world):
    root, store, _ = world
    path = runner.folder(root)
    state = runner.State(classical.CANDIDATE, "2026-02-20", 10_000.0, 0.0, 1.0, "2026-02-27")
    runner.save_state(path, state)
    for date, equity in (("2026-02-20", 10_000.0), ("2026-02-27", 6_000.0)):
        runner.append(path, "equity.jsonl", {"date": date, "price": 100.0, "target": 1.0, "equity": equity})
    assert "DRIFT" in report.drift_report(root, store, Costs())
    # Dates the backtest has no bars for yet cannot be compared and are not flagged.
    path2 = runner.folder(root / "other")
    runner.save_state(
        path2, runner.State(classical.CANDIDATE, "2026-03-05", 10_000.0, 0.0, 1.0, "2026-03-06")
    )
    for date in ("2026-03-05", "2026-03-06"):
        runner.append(path2, "equity.jsonl", {"date": date, "price": 100.0, "target": 1.0, "equity": 9_000.0})
    assert "tracking the backtest" in report.drift_report(root / "other", store, Costs())


def test_command_line_run_and_report(world, monkeypatch, capsys):
    root, _, frame = world
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    monkeypatch.setattr(cli, "make_client", lambda: market(full, 150.0))
    monkeypatch.setattr(cli, "now", lambda: NOW)
    assert lab(root, "paper", "run") == EXIT_OK
    assert "paper: decided target exposure" in capsys.readouterr().out
    assert lab(root, "paper", "run") == EXIT_OK
    assert "already decided today" in capsys.readouterr().out
    assert lab(root, "paper", "report") == EXIT_OK
    assert "Not enough days" in capsys.readouterr().out


def test_command_line_waits_without_data_and_reports_errors(world, monkeypatch, capsys):
    root, _, frame = world
    monkeypatch.setattr(cli, "now", lambda: NOW)
    monkeypatch.setattr(cli, "make_client", lambda: market(frame, 150.0))
    assert lab(root, "paper", "run") == cli.EXIT_WAITING
    assert "not available yet" in capsys.readouterr().out
    full = with_yesterday(frame, frame["close"].iloc[-1])
    monkeypatch.setattr(cli, "make_client", lambda: market(full, 0))  # a ticker that returns junk
    assert lab(root, "paper", "run") == cli.EXIT_WAITING
    assert "coinbase ticker" in capsys.readouterr().out


def test_default_client_is_a_real_http_client():
    assert isinstance(cli.make_client(), HttpClient)
    assert cli.now().tzinfo is not None


def test_a_feed_with_no_new_candles_still_decides_from_the_stored_history(world):
    root, store, frame = world
    full = with_yesterday(frame, frame["close"].iloc[-1] * 1.02)
    store.write(classical.DAILY, full.iloc[[-1]], ["product", "granularity", EVENT_TIME])
    silent = FakeClient(lambda url, params: {"price": "150.0"} if url.endswith("/ticker") else [])
    result = runner.run_once(root, store, silent, NOW, COSTS)
    assert result.status == "decided"
