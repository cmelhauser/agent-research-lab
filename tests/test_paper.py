"""Paper trading: simulated broker, once-a-day runner, drift report and command line."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient
from test_paper_etf import bars as etf_bars

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.errors import DataError, LabError
from lab.paper import broker, cli, etf, report, runner, shadow
from lab.research import classical, portfolio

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
        with pytest.raises(LabError, match="between 0 and 1"):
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
    assert lab(root, "paper", "run") == cli.EXIT_OK  # a benign wait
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


# --- The shadow account: btc+eth-ensemble ------------------------------------------------------------------


def eth_frame(last_day: str, close: np.ndarray) -> pd.DataFrame:
    return daily_frame(last_day, close).assign(product="ETH-USD")


def two_markets(btc: pd.DataFrame, eth: pd.DataFrame, btc_price: float, eth_price: float):
    """A fake Coinbase serving both products' candles and tickers."""

    def route(url, params):
        product = "ETH-USD" if "ETH-USD" in url else "BTC-USD"
        frame, price = (eth, eth_price) if product == "ETH-USD" else (btc, btc_price)
        if url.endswith("/ticker"):
            return {"price": str(price)}
        start, end = pd.Timestamp(params["start"]), pd.Timestamp(params["end"])
        inside = frame[(frame[EVENT_TIME] >= start) & (frame[EVENT_TIME] < end)]
        return [
            [int(t.timestamp()), r.low, r.high, r.open, r.close, r.volume]
            for t, r in zip(inside[EVENT_TIME], inside.itertuples(), strict=True)
        ]

    return FakeClient(route)


@pytest.fixture
def shadow_world(tmp_path):
    store = Store(tmp_path / "data")
    btc = daily_frame("2026-02-27", closes())
    eth = eth_frame("2026-02-27", closes() * 0.5)
    store.write(classical.DAILY, btc, ["product", "granularity", EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, ["product", "granularity", EVENT_TIME])
    days = pd.date_range(end="2026-02-20", periods=200, freq="D", tz="UTC")
    index = pd.DataFrame(
        {
            EVENT_TIME: days,
            AVAILABLE_AT: days + pd.Timedelta(days=1),
            "series": "DTWEXBGS",
            "value": np.linspace(120, 100, 200),
        }
    )
    store.write("fred/DTWEXBGS", index, ["series", EVENT_TIME])
    return tmp_path, store, btc, eth


def with_next_day(frame: pd.DataFrame, product: str, factor: float) -> pd.DataFrame:
    close = np.append(frame["close"].to_numpy(), frame["close"].iloc[-1] * factor)
    row = daily_frame("2026-02-28", close).assign(product=product).iloc[[-1]]
    return pd.concat([frame, row], ignore_index=True)


def test_shadow_first_run_trades_both_legs_and_logs(shadow_world):
    root, store, btc, eth = shadow_world
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    result = shadow.run_shadow(root, store, two_markets(btc2, eth2, 150.0, 75.0), NOW, COSTS)
    assert result.status == "decided"
    assert set(result.targets) == {"BTC-USD", "ETH-USD"}
    assert len(result.fills) == 2
    path = runner.folder(root, portfolio.CANDIDATE)
    state = shadow.load_state(path)
    assert state.last_decision == "2026-03-01"
    assert state.legs["BTC-USD"]["coin"] > 0
    assert len(runner.read_log(path, "trades.jsonl")) == 2
    assert {row["asset"] for row in runner.read_log(path, "trades.jsonl")} == {"BTC-USD", "ETH-USD"}
    assert len(runner.read_log(path, "equity.jsonl")) == 1
    again = shadow.run_shadow(
        root, store, two_markets(btc2, eth2, 150.0, 75.0), NOW + timedelta(hours=2), COSTS
    )
    assert again.status == "already decided today"
    assert len(runner.read_log(path, "equity.jsonl")) == 1


def test_shadow_waits_when_either_asset_is_missing_yesterday(shadow_world):
    root, store, btc, eth = shadow_world
    btc2 = with_next_day(btc, "BTC-USD", 1.02)  # ETH has no candle for yesterday
    result = shadow.run_shadow(root, store, two_markets(btc2, eth, 150.0, 75.0), NOW, COSTS)
    assert result.status == "yesterday's ETH-USD candle is not available yet"
    assert shadow.load_state(runner.folder(root, portfolio.CANDIDATE)) is None


def test_shadow_report_needs_two_days_then_tracks_the_backtest(shadow_world):
    root, store, btc, eth = shadow_world
    assert "Not enough days" in shadow.shadow_report(root, store, Costs())
    btc1, eth1 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    shadow.run_shadow(
        root,
        store,
        two_markets(btc1, eth1, float(btc1["close"].iloc[-1]), float(eth1["close"].iloc[-1])),
        NOW,
        COSTS,
    )
    day2 = [
        pd.concat(
            [
                f,
                daily_frame("2026-03-01", np.append(f["close"].to_numpy(), f["close"].iloc[-1] * 1.01))
                .assign(product=p)
                .iloc[[-1]],
            ],
            ignore_index=True,
        )
        for f, p in ((btc1, "BTC-USD"), (eth1, "ETH-USD"))
    ]
    market2 = two_markets(
        day2[0], day2[1], float(day2[0]["close"].iloc[-1]), float(day2[1]["close"].iloc[-1])
    )
    shadow.run_shadow(root, store, market2, NOW + timedelta(days=1), COSTS)
    text = shadow.shadow_report(root, store, Costs(5.0, 5.0))
    assert "Started 2026-03-01" in text
    assert "days logged | 2" in text
    assert "tracking the backtest" in text


def test_shadow_report_flags_drift(shadow_world):
    root, store, _, _ = shadow_world
    path = runner.folder(root, portfolio.CANDIDATE)
    runner.save_state(
        path, shadow.ShadowState(portfolio.CANDIDATE, "2026-02-20", 10_000.0, last_decision="2026-02-27")
    )
    for date, equity in (("2026-02-20", 10_000.0), ("2026-02-27", 6_000.0)):
        runner.append(path, "equity.jsonl", {"date": date, "equity": equity, "prices": {}, "targets": {}})
    assert "DRIFT" in shadow.shadow_report(root, store, Costs())
    # Dates the backtest has no bars for yet cannot be compared and are not flagged.
    other = runner.folder(root / "other", portfolio.CANDIDATE)
    runner.save_state(
        other, shadow.ShadowState(portfolio.CANDIDATE, "2026-03-05", 10_000.0, last_decision="2026-03-06")
    )
    for date in ("2026-03-05", "2026-03-06"):
        runner.append(other, "equity.jsonl", {"date": date, "equity": 9_000.0, "prices": {}, "targets": {}})
    assert "tracking the backtest" in shadow.shadow_report(root / "other", store, Costs())


def test_command_line_runs_and_reports_both_accounts(shadow_world, monkeypatch, capsys):
    root, _, btc, eth = shadow_world
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)
    monkeypatch.setattr(cli, "make_client", lambda: two_markets(btc2, eth2, 150.0, 75.0))
    monkeypatch.setattr(cli, "now", lambda: NOW)
    monkeypatch.setattr(etf, "refresh_prices", lambda *_: {t: etf_bars(t, "2026-02-27") for t in etf.TICKERS})
    assert lab(root, "paper", "run", "--account", "all") == EXIT_OK
    out = capsys.readouterr().out
    assert "paper: decided target exposure" in out
    assert "paper shadow: decided target exposures" in out
    assert "paper dollar: decided target exposures" in out
    assert "paper etf: decided holdings" in out
    assert lab(root, "paper", "run", "--account", "all") == EXIT_OK
    again = capsys.readouterr().out
    assert "paper shadow: already decided today" in again
    assert "paper dollar: already decided today" in again
    assert "paper etf: already decided today" in again
    assert lab(root, "paper", "report", "--account", "all") == EXIT_OK
    assert capsys.readouterr().out.count("Not enough days") == 6
    assert lab(root, "paper", "run", "--account", "shadow") == EXIT_OK  # only the shadow account


def test_command_line_shadow_waits_without_data_and_reports_errors(shadow_world, monkeypatch, capsys):
    root, _, btc, eth = shadow_world
    monkeypatch.setattr(cli, "now", lambda: NOW)
    monkeypatch.setattr(cli, "make_client", lambda: two_markets(btc, eth, 150.0, 75.0))
    assert lab(root, "paper", "run", "--account", "shadow") == cli.EXIT_OK  # a benign wait
    assert "paper shadow: yesterday's BTC-USD candle is not available yet" in capsys.readouterr().out
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 1.02)

    def junk(url, params):
        return (
            {"nope": 1}
            if url.endswith("/ticker")
            else two_markets(btc2, eth2, 1.0, 1.0).get_json(url, params)
        )

    monkeypatch.setattr(cli, "make_client", lambda: FakeClient(junk))
    assert lab(root, "paper", "run", "--account", "shadow") == cli.EXIT_WAITING
    assert "paper shadow: coinbase ticker" in capsys.readouterr().out


def test_the_launcher_runs_both_accounts():
    script = (Path(__file__).resolve().parents[1] / "scripts" / "paper.sh").read_text(encoding="utf-8")
    assert "paper run --account all" in script


def test_a_falling_asset_leaves_its_leg_in_cash(tmp_path):
    store = Store(tmp_path / "data")
    btc = daily_frame("2026-02-27", closes())
    eth = eth_frame("2026-02-27", closes(kind="down"))
    store.write(classical.DAILY, btc, ["product", "granularity", EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, ["product", "granularity", EVENT_TIME])
    btc2, eth2 = with_next_day(btc, "BTC-USD", 1.02), with_next_day(eth, "ETH-USD", 0.99)
    result = shadow.run_shadow(tmp_path, store, two_markets(btc2, eth2, 150.0, 30.0), NOW, COSTS)
    assert result.targets["ETH-USD"] == 0.0
    assert len(result.fills) == 1  # only the BTC leg traded
    state = shadow.load_state(runner.folder(tmp_path, portfolio.CANDIDATE))
    assert state.legs["ETH-USD"] == {"cash": 5_000.0, "coin": 0.0}


def test_the_shadow_report_can_be_printed_on_its_own(shadow_world, capsys):
    root, _, _, _ = shadow_world
    assert lab(root, "paper", "report", "--account", "shadow") == EXIT_OK
    assert capsys.readouterr().out.count("Not enough days") == 1


def test_expected_path_books_the_newest_closed_bar_for_the_day_after():
    days = pd.date_range("2026-10-15", periods=3, freq="D", tz="UTC")
    path = report.expected_path(pd.Series([0.10, -0.10, 0.05], index=days))
    assert path.iloc[0] == 1.0
    assert path.loc[days[2]] == pytest.approx(1.1 * 0.9)
    assert path.loc[days[2] + pd.Timedelta(days=1)] == pytest.approx(1.1 * 0.9 * 1.05)
    assert len(report.expected_path(pd.Series([], index=days[:0], dtype=float))) == 0


def test_a_retry_cannot_add_a_second_equity_row_for_a_date(tmp_path):
    assert runner.append_dated(tmp_path, "equity.jsonl", {"date": "2026-10-20", "equity": 1.0}) is True
    assert runner.append_dated(tmp_path, "equity.jsonl", {"date": "2026-10-20", "equity": 2.0}) is False
    assert runner.append_dated(tmp_path, "equity.jsonl", {"date": "2026-10-21", "equity": 3.0}) is True
    assert [r["equity"] for r in runner.read_log(tmp_path, "equity.jsonl")] == [1.0, 3.0]


def test_after_a_long_downtime_the_refresh_starts_at_the_last_stored_bar(tmp_path):
    store = Store(tmp_path / "data")
    last = (pd.Timestamp(NOW).tz_convert("UTC").normalize() - pd.Timedelta(days=40)).strftime("%Y-%m-%d")
    store.write(classical.DAILY, daily_frame(last, closes()), ["product", "granularity", EVENT_TIME])
    asked = []

    def route(_url, params):
        asked.append(pd.Timestamp(params["start"]))
        return []

    runner.refresh_daily(store, FakeClient(route), NOW)
    assert asked[0] == pd.Timestamp(last, tz="UTC") - pd.Timedelta(days=1)  # not 10 days back
    fresh = Store(tmp_path / "fresh")
    with pytest.raises(DataError, match="has not been fetched"):  # nothing stored and nothing returned
        runner.refresh_daily(fresh, FakeClient(route), NOW)
    assert asked[1] == pd.Timestamp(NOW).tz_convert("UTC").normalize() - pd.Timedelta(
        days=runner.REFRESH_DAYS
    )


def test_a_torn_last_log_line_is_ignored_but_a_bad_line_in_the_middle_is_an_error(tmp_path):
    runner.append(tmp_path, "x.jsonl", {"n": 1})
    with (tmp_path / "x.jsonl").open("a", encoding="utf-8") as f:
        f.write('{"n": 2, "tru')  # a crash in the middle of an append
    assert runner.read_log(tmp_path, "x.jsonl") == [{"n": 1}]
    runner.append(tmp_path, "y.jsonl", {"n": 1})
    with (tmp_path / "y.jsonl").open("a", encoding="utf-8") as f:
        f.write("not json\n")
    runner.append(tmp_path, "y.jsonl", {"n": 3})
    with pytest.raises(DataError, match="line 2"):
        runner.read_log(tmp_path, "y.jsonl")
    assert not runner.read_log(tmp_path, "missing.jsonl")
