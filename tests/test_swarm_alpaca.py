"""The swarm book on the Alpaca paper account: target, sheet, market hours, repeats and tracking."""

import pytest
from conftest import lab
from test_alpaca import ACCOUNT, CLOCK, Paper, http_error

from lab.errors import LabError
from lab.execution import alpaca, swarm_alpaca
from lab.execution.alpaca import Alpaca
from lab.execution.binance_us import Credentials
from lab.paper import cli, pilot, runner

BOOK = {"BTC-USD": 0.4, "ETH-USD": 0.1, "SPY": 0.1, "DBMF": 0.05}


def decision(date="2026-10-23", book=None, scale=0.5, guard=None):
    return {
        "date": date,
        "book": BOOK if book is None else book,
        "scale": scale,
        "guard": guard,
        "members": {},
    }


def seed(root, swarm=None, sol=0.8, date="2026-10-23"):
    for item in swarm or [decision(date)]:
        runner.append(runner.folder(root, "swarm"), "decisions.jsonl", item)
    runner.append(runner.folder(root, pilot.SOL_RULE), "equity.jsonl", {"date": date, "target": sol})


def paper_with(routes, *, trading=True):
    exchange = Paper(routes)
    return Alpaca(Credentials("k", "s"), trading=trading, opener=exchange), exchange


def position(symbol, value):
    return {"symbol": symbol, "qty": "1", "market_value": str(value)}


OPEN = {**CLOCK, "is_open": True}
ROUTES = {
    ("GET", "/v2/account"): ACCOUNT,
    ("GET", "/v2/positions"): [],
    ("GET", "/v2/clock"): OPEN,
    ("POST", "/v2/orders"): {"id": "o1", "status": "pending_new"},
}


def test_the_target_maps_crypto_to_alpaca_symbols_and_adds_the_sol_satellite_at_the_swarms_scale(tmp_path):
    seed(tmp_path, sol=0.8)
    got = swarm_alpaca.target(tmp_path)
    assert got.date == "2026-10-23"
    assert got.weights["BTC/USD"] == 0.4
    assert got.weights["ETH/USD"] == 0.1
    assert got.weights["SPY"] == 0.1
    assert got.weights["SOL/USD"] == pytest.approx(pilot.SOL_CAP * 0.8 * 0.5)


def test_a_fired_guard_leaves_no_book_and_no_satellite_and_a_missing_decision_is_explained(tmp_path):
    seed(tmp_path, swarm=[decision(book={}, guard="fired")], sol=1.0)
    assert swarm_alpaca.target(tmp_path).weights == {}
    with pytest.raises(LabError, match="no swarm decision yet"):
        swarm_alpaca.target(tmp_path / "none")


def test_a_satellite_on_a_coin_already_in_the_book_adds_to_it(tmp_path):
    seed(tmp_path, swarm=[decision(book={"SOL-USD": 0.1})], sol=1.0)
    assert swarm_alpaca.target(tmp_path).weights["SOL/USD"] == pytest.approx(0.1 + pilot.SOL_CAP * 0.5)


def test_alpaca_lists_a_crypto_position_without_the_slash():
    held = swarm_alpaca.held_by_symbol({"BTCUSD": {"market_value": 5.0}, "SPY": {"market_value": 7.0}})
    assert set(held) == {"BTC/USD", "SPY"}


def test_a_closed_market_defers_stocks_and_not_crypto():
    crypto = swarm_alpaca.EtfOrder("BTC/USD", "buy", 10.0, "d-BTCUSD-buy")
    stock = swarm_alpaca.EtfOrder("SPY", "buy", 10.0, "d-SPY-buy")
    assert swarm_alpaca.sendable([crypto, stock], market_open=False) == ([crypto], [stock])
    assert swarm_alpaca.sendable([crypto, stock], market_open=True) == ([crypto, stock], [])


def test_the_sheet_sells_what_the_book_dropped_and_buys_crypto_without_sending(tmp_path):
    seed(tmp_path)
    routes = {**ROUTES, ("GET", "/v2/positions"): [position("BIL", 100.0), position("SPY", 100.0)]}
    paper, exchange = paper_with(routes, trading=False)
    records = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=False)
    by_symbol = {r["symbol"]: r for r in records}
    assert by_symbol["BIL"]["side"] == "sell"
    assert by_symbol["BIL"]["notional"] == 100.0
    assert by_symbol["BTC/USD"]["side"] == "buy"
    assert by_symbol["BTC/USD"]["client_id"] == "2026-10-23-BTCUSD-buy"
    assert not any(r["method"] == "POST" for r in exchange.requests)
    assert all(r["sent"] is False for r in records)
    assert next(r["side"] for r in records) == "sell"


def test_send_places_crypto_as_gtc_and_stocks_as_day_orders_and_logs_them(tmp_path):
    seed(tmp_path)
    paper, exchange = paper_with(ROUTES)
    records = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    posts = {p["body"]["symbol"]: p["body"] for p in exchange.requests if p["method"] == "POST"}
    assert posts["BTC/USD"]["time_in_force"] == "gtc"
    assert posts["SPY"]["time_in_force"] == "day"
    assert posts["BTC/USD"]["client_order_id"] == "2026-10-23-BTCUSD-buy"
    assert all(r["accepted"] for r in records)
    assert len(runner.read_log(runner.folder(tmp_path, swarm_alpaca.RULE), "orders.jsonl")) == len(records)


def test_a_closed_market_still_sends_crypto_and_reports_the_stocks_as_deferred(tmp_path):
    seed(tmp_path)
    closed = {**ROUTES, ("GET", "/v2/clock"): {**CLOCK, "is_open": False}}
    paper, exchange = paper_with(closed)
    records = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    sent = {p["body"]["symbol"] for p in exchange.requests if p["method"] == "POST"}
    assert sent == {"BTC/USD", "ETH/USD", "SOL/USD"}
    deferred = [r for r in records if r.get("message") == "deferred: market closed"]
    assert {r["symbol"] for r in deferred} == {"SPY", "DBMF"}
    assert all(r["sent"] is False for r in deferred)


def test_a_second_run_the_same_day_sends_nothing_that_was_accepted(tmp_path):
    seed(tmp_path)
    paper, exchange = paper_with(ROUTES)
    first = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    again = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    assert again == []
    assert len([r for r in exchange.requests if r["method"] == "POST"]) == len(first)
    tomorrow = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-24", send=True)
    assert tomorrow  # a new day gets new client ids


def test_a_rejected_order_may_be_tried_again_and_the_reason_is_logged(tmp_path):
    seed(tmp_path)
    refuse = {**ROUTES, ("POST", "/v2/orders"): http_error(422, {"message": "insufficient balance"})}
    paper, _ = paper_with(refuse)
    first = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    assert not any(r["accepted"] for r in first)
    assert first[0]["message"] == "alpaca refused the order: insufficient balance"
    assert swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)


def test_a_blocked_account_is_refused_and_a_clock_is_only_read_when_something_must_be_sent(tmp_path):
    seed(tmp_path)
    blocked = {**ROUTES, ("GET", "/v2/account"): {**ACCOUNT, "account_blocked": True}}
    with pytest.raises(LabError, match="blocked"):
        swarm_alpaca.rebalance(tmp_path, paper_with(blocked)[0], "2026-10-23", send=True)
    held = [position(s.replace("/", ""), w * 250.0) for s, w in swarm_alpaca.target(tmp_path).weights.items()]
    quiet = {**ROUTES, ("GET", "/v2/positions"): held, ("GET", "/v2/clock"): http_error(500, None)}
    paper, exchange = paper_with(quiet)
    assert swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True) == []
    assert not any(r["path"] == "/v2/clock" for r in exchange.requests)


def test_each_run_records_the_equity_once_a_day(tmp_path):
    seed(tmp_path)
    paper, _ = paper_with(ROUTES, trading=False)
    swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=False)
    swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=False)
    swarm_alpaca.rebalance(tmp_path, paper, "2026-10-24", send=False)
    rows = runner.read_log(runner.folder(tmp_path, swarm_alpaca.RULE), "equity.jsonl")
    assert [r["date"] for r in rows] == ["2026-10-23", "2026-10-24"]
    assert rows[0]["equity"] == 250.5


def snapshots(root, rule, rows):
    for date, equity in rows:
        runner.append(runner.folder(root, rule), "equity.jsonl", {"date": date, "equity": equity})


def test_tracking_compares_growth_over_the_same_dates_and_flags_a_gap_over_two_points(tmp_path):
    assert swarm_alpaca.track(tmp_path) is None
    snapshots(tmp_path, swarm_alpaca.RULE, [("2026-10-23", 250.0), ("2026-10-26", 255.0)])
    snapshots(tmp_path, "swarm", [("2026-10-23", 10000.0), ("2026-10-26", 10200.0)])
    found = swarm_alpaca.track(tmp_path)
    assert found.alpaca == pytest.approx(0.02)
    assert found.swarm == pytest.approx(0.02)
    assert found.gap == pytest.approx(0.0)
    assert not found.off
    far = swarm_alpaca.Tracking("a", "b", 0.05, 0.02)
    assert far.off
    assert not swarm_alpaca.Tracking("a", "b", 0.04, 0.02).off  # exactly two points is within the limit


def test_tracking_without_the_swarm_dates_has_no_gap(tmp_path):
    snapshots(tmp_path, swarm_alpaca.RULE, [("2026-10-23", 250.0), ("2026-10-26", 255.0)])
    found = swarm_alpaca.track(tmp_path)
    assert found.swarm is None
    assert found.gap is None
    assert not found.off
    assert "swarm account n/a" in swarm_alpaca.tracking_text(found)
    assert "fewer than two" in swarm_alpaca.tracking_text(None)
    flagged = swarm_alpaca.tracking_text(swarm_alpaca.Tracking("a", "b", 0.05, 0.0))
    assert "gap +5.00 points" in flagged
    assert "OFF" in flagged


def fake(monkeypatch, routes=None, seen=None):
    exchange = Paper(routes or ROUTES)

    def factory(creds, trading=False):
        if seen is not None:
            seen.append(trading)
        return Alpaca(creds, trading=trading, opener=exchange)

    monkeypatch.setattr(cli, "Alpaca", factory)
    return exchange


def test_the_command_prints_the_sheet_and_sends_only_with_an_expected_account(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(alpaca.KEY_ENV, "k")
    monkeypatch.setenv(alpaca.SECRET_ENV, "s")
    monkeypatch.delenv(cli.ACCOUNT_ENV, raising=False)
    seed(tmp_path)
    seen = []
    exchange = fake(monkeypatch, seen=seen)
    assert lab(tmp_path, "paper", "alpaca-run") == 0
    out = capsys.readouterr().out
    assert "sheet only" in out
    assert "BTC/USD" in out
    assert not any(r["method"] == "POST" for r in exchange.requests)
    assert lab(tmp_path, "paper", "alpaca-run", "--send") == 2  # no account named
    assert cli.ACCOUNT_ENV in capsys.readouterr().err
    monkeypatch.setenv(cli.ACCOUNT_ENV, "PA0TEST1234")
    assert lab(tmp_path, "paper", "alpaca-run", "--send") == 0
    assert "SENDING" in capsys.readouterr().out
    assert seen == [False, True, True]
    monkeypatch.setenv(cli.ACCOUNT_ENV, "PA0OTHER9999")
    assert lab(tmp_path, "paper", "alpaca-run") == 2
    assert "not the one you expect" in capsys.readouterr().err


def test_the_track_command_exits_one_only_when_the_accounts_have_drifted(tmp_path, capsys):
    assert lab(tmp_path, "paper", "alpaca-track") == 0
    snapshots(tmp_path, swarm_alpaca.RULE, [("2026-10-23", 250.0), ("2026-10-26", 262.5)])
    snapshots(tmp_path, "swarm", [("2026-10-23", 10000.0), ("2026-10-26", 10000.0)])
    assert lab(tmp_path, "paper", "alpaca-track") == 1
    assert "OFF" in capsys.readouterr().out


def test_a_buy_waits_when_cash_cannot_cover_it_until_the_sells_have_filled():
    sell = swarm_alpaca.EtfOrder("BIL", "sell", 100.0, "d-BIL-sell")
    big = swarm_alpaca.EtfOrder("BTC/USD", "buy", 60.0, "d-BTCUSD-buy")
    small = swarm_alpaca.EtfOrder("ETH/USD", "buy", 20.0, "d-ETHUSD-buy")
    now, waiting = swarm_alpaca.affordable([sell, big, small], cash=70.0)
    assert now == [sell, big]  # 70 covers the 60; the sell proceeds are not counted yet
    assert waiting == [small]
    assert swarm_alpaca.affordable([big], cash=60.0) == ([big], [])
    assert swarm_alpaca.affordable([big], cash=59.99) == ([], [big])


def test_with_no_cash_a_run_sends_the_sells_and_holds_the_buys(tmp_path):
    seed(tmp_path)
    broke = {
        **ROUTES,
        ("GET", "/v2/account"): {**ACCOUNT, "cash": "0.05"},
        ("GET", "/v2/positions"): [position("BIL", 250.0)],
    }
    paper, exchange = paper_with(broke)
    records = swarm_alpaca.rebalance(tmp_path, paper, "2026-10-23", send=True)
    sent = [p["body"]["symbol"] for p in exchange.requests if p["method"] == "POST"]
    assert sent == ["BIL"]
    waiting = [r for r in records if r["message"] == "deferred: cash comes from sells not yet filled"]
    assert {r["symbol"] for r in waiting} >= {"BTC/USD", "ETH/USD"}
    # the next hourly run, with the cash in, places the buys
    cash_in = {**broke, ("GET", "/v2/account"): ACCOUNT, ("GET", "/v2/positions"): []}
    later, later_exchange = paper_with(cash_in)
    swarm_alpaca.rebalance(tmp_path, later, "2026-10-23", send=True)
    assert "BTC/USD" in [p["body"]["symbol"] for p in later_exchange.requests if p["method"] == "POST"]


def test_an_env_file_can_name_the_account_to_trade(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(cli.ACCOUNT_ENV, raising=False)
    (tmp_path / ".env").write_text(
        "ALPACA_API_KEY=k\nALPACA_API_SECRET=s\nALPACA_ACCOUNT_NUMBER=PA0TEST1234\n", encoding="utf-8"
    )
    seed(tmp_path)
    fake(monkeypatch)
    assert lab(tmp_path, "paper", "alpaca-run", "--env-file", ".env", "--send") == 0
    assert "SENDING" in capsys.readouterr().out
