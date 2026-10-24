"""The ETF sleeves' Alpaca paper order sheet: targets, sizing, sells first, market hours and the command."""

import pytest
from conftest import lab
from test_alpaca import ACCOUNT, CLOCK, Paper, http_error

from lab.errors import LabError
from lab.execution import alpaca, etf_sleeve
from lab.execution.alpaca import Alpaca
from lab.execution.binance_us import Credentials
from lab.paper import cli, runner

WEIGHTS = {"BIL": 0.5, "DBMF": 1 / 3, "PDBC": 1 / 12, "SPY": 1 / 12}


def seed_target(root, weights=None, date="2026-10-23"):
    runner.append(
        runner.folder(root, etf_sleeve.SOURCE),
        "equity.jsonl",
        {"bar": "2026-10-21", "date": date, "equity": 10000.0, "weights": weights or WEIGHTS},
    )


def paper_with(routes, *, trading=True):
    exchange = Paper(routes)
    return Alpaca(Credentials("k", "s"), trading=trading, opener=exchange), exchange


def position(value):
    return {"market_value": value, "qty": 1.0}


def test_the_sheet_buys_to_the_weights_on_an_empty_account():
    orders = etf_sleeve.order_sheet(250.0, {}, WEIGHTS, "2026-10-23")
    assert {o.symbol: o.notional for o in orders} == {
        "BIL": 125.0,
        "DBMF": 83.33,
        "PDBC": 20.83,
        "SPY": 20.83,
    }
    assert {o.side for o in orders} == {"buy"}
    assert orders[0].client_id == "2026-10-23-BIL-buy"


def test_sells_come_first_a_position_outside_the_weights_is_closed_and_a_sell_never_exceeds_the_holding():
    held = {"BIL": position(200.0), "GLD": position(30.0), "SPY": position(20.0)}
    orders = etf_sleeve.order_sheet(250.0, held, {"BIL": 0.5, "SPY": 0.5}, "2026-10-23")
    assert [(o.symbol, o.side, o.notional) for o in orders] == [
        ("BIL", "sell", 75.0),
        ("GLD", "sell", 30.0),
        ("SPY", "buy", 105.0),
    ]
    assert etf_sleeve.order_sheet(250.0, {"X": position(10.0)}, {}, "d")[0].notional == 10.0


def test_a_move_under_a_dollar_or_inside_the_band_is_skipped_but_a_small_close_is_not():
    assert (
        etf_sleeve.order_sheet(1000.0, {"SPY": position(500.0)}, {"SPY": 0.5099}, "d") == []
    )  # 0.99 dollars
    assert (
        etf_sleeve.order_sheet(1000.0, {"SPY": position(500.0)}, {"SPY": 0.5199}, "d") == []
    )  # 20 dollars = band? no
    assert etf_sleeve.order_sheet(1000.0, {"SPY": position(500.0)}, {"SPY": 0.52}, "d")[0].notional == 20.0
    assert etf_sleeve.order_sheet(1000.0, {"SPY": position(1.5)}, {}, "d")[0].notional == 1.5
    assert etf_sleeve.order_sheet(1000.0, {"SPY": position(0.9)}, {}, "d") == []


def test_the_target_is_the_newest_decision_and_a_missing_one_is_explained(tmp_path):
    with pytest.raises(LabError, match="has no decision yet"):
        etf_sleeve.target_weights(tmp_path)
    seed_target(tmp_path, {"BIL": 1.0}, "2026-10-22")
    seed_target(tmp_path, WEIGHTS, "2026-10-23")
    date, weights = etf_sleeve.target_weights(tmp_path)
    assert date == "2026-10-23"
    assert weights["DBMF"] == pytest.approx(1 / 3)


ROUTES = {
    ("GET", "/v2/account"): ACCOUNT,
    ("GET", "/v2/positions"): [],
    ("GET", "/v2/clock"): {**CLOCK, "is_open": True},
    ("POST", "/v2/orders"): {"id": "ord-1", "status": "accepted"},
}


def test_without_send_nothing_is_placed_or_logged(tmp_path):
    seed_target(tmp_path)
    paper, exchange = paper_with(ROUTES, trading=False)
    records = etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=False)
    assert len(records) == 4
    assert all(r["sent"] is False and "order_id" not in r for r in records)
    assert not any(r["method"] == "POST" for r in exchange.requests)
    assert not runner.read_log(runner.folder(tmp_path, etf_sleeve.RULE), "orders.jsonl")


def test_send_places_each_order_and_logs_it(tmp_path):
    seed_target(tmp_path)
    paper, exchange = paper_with(ROUTES)
    records = etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=True)
    posts = [r for r in exchange.requests if r["method"] == "POST"]
    assert [p["body"]["symbol"] for p in posts] == ["BIL", "DBMF", "PDBC", "SPY"]
    assert posts[0]["body"]["notional"] == "125.25"
    assert all(r["accepted"] and r["target_date"] == "2026-10-23" for r in records)
    assert len(runner.read_log(runner.folder(tmp_path, etf_sleeve.RULE), "orders.jsonl")) == 4


def test_send_is_refused_while_the_market_is_closed_and_for_a_blocked_account(tmp_path):
    seed_target(tmp_path)
    closed = {**ROUTES, ("GET", "/v2/clock"): {**CLOCK, "is_open": False}}
    paper, exchange = paper_with(closed)
    with pytest.raises(LabError, match="market is closed"):
        etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=True)
    assert not any(r["method"] == "POST" for r in exchange.requests)
    assert etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=False)  # a sheet needs no open market
    blocked = {**ROUTES, ("GET", "/v2/account"): {**ACCOUNT, "trading_blocked": True}}
    with pytest.raises(LabError, match="blocked"):
        etf_sleeve.rebalance(tmp_path, paper_with(blocked)[0], "2026-10-23", send=True)


def test_an_account_inside_the_band_sends_no_clock_check_and_no_orders(tmp_path):
    seed_target(tmp_path)
    held = [{"symbol": s, "qty": "1", "market_value": str(w * 250.0)} for s, w in WEIGHTS.items()]
    routes = {**ROUTES, ("GET", "/v2/positions"): held, ("GET", "/v2/clock"): http_error(500, None)}
    paper, exchange = paper_with(routes)
    assert not etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=True)
    assert not any(r["path"] == "/v2/clock" for r in exchange.requests)


def test_an_exchange_refusal_is_logged_not_raised(tmp_path):
    seed_target(tmp_path, {"SPY": 1.0})
    routes = {
        **ROUTES,
        ("POST", "/v2/orders"): http_error(422, {"message": "client_order_id must be unique"}),
    }
    records = etf_sleeve.rebalance(tmp_path, paper_with(routes)[0], "2026-10-23", send=True)
    assert records[0]["accepted"] is False
    assert records[0]["message"] == "alpaca refused the order: client_order_id must be unique"


def fake(monkeypatch, routes=None, seen=None):
    exchange = Paper(routes or ROUTES)

    def factory(creds, trading=False):
        if seen is not None:
            seen.append(trading)
        return Alpaca(creds, trading=trading, opener=exchange)

    monkeypatch.setattr(cli, "Alpaca", factory)
    return exchange


def test_the_command_prints_the_sheet_without_sending_and_sends_only_when_asked(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv(alpaca.KEY_ENV, "env-key")
    monkeypatch.setenv(alpaca.SECRET_ENV, "env-secret")
    seed_target(tmp_path)
    seen = []
    exchange = fake(monkeypatch, seen=seen)
    assert lab(tmp_path, "paper", "etf-orders") == 0
    out = capsys.readouterr().out
    assert "sheet only" in out
    assert "BIL" in out
    assert "$125.25" in out
    assert seen == [False]
    assert not any(r["method"] == "POST" for r in exchange.requests)
    monkeypatch.setenv("ALPACA_ACCOUNT_NUMBER", "PA0TEST1234")  # sending needs the account named
    assert lab(tmp_path, "paper", "etf-orders", "--send") == 0
    sent = capsys.readouterr().out
    assert "SENDING" in sent
    assert "-> accepted" in sent
    assert seen == [False, True]


def test_the_command_needs_the_keys_and_the_right_account(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv(alpaca.KEY_ENV, raising=False)
    monkeypatch.delenv(alpaca.SECRET_ENV, raising=False)
    assert lab(tmp_path, "paper", "etf-orders") == 2
    assert "ALPACA_API_KEY" in capsys.readouterr().err
    monkeypatch.setenv(alpaca.KEY_ENV, "k")
    monkeypatch.setenv(alpaca.SECRET_ENV, "s")
    fake(monkeypatch)
    seed_target(tmp_path)
    assert lab(tmp_path, "paper", "etf-orders", "--expect-account", "PA0OTHER9999") == 2
    assert "ending 1234, not the one you expect" in capsys.readouterr().err


def test_an_account_inside_the_band_prints_that_the_command_found_nothing_to_do(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setenv(alpaca.KEY_ENV, "k")
    monkeypatch.setenv(alpaca.SECRET_ENV, "s")
    seed_target(tmp_path)
    held = [{"symbol": s, "qty": "1", "market_value": str(w * 250.0)} for s, w in WEIGHTS.items()]
    fake(monkeypatch, {**ROUTES, ("GET", "/v2/positions"): held})
    assert lab(tmp_path, "paper", "etf-orders") == 0
    assert "no orders: the account is inside the band" in capsys.readouterr().out


def snapshot(root, rule, rows):
    for date, equity in rows:
        runner.append(runner.folder(root, rule), "equity.jsonl", {"date": date, "equity": equity})


def test_each_rebalance_records_the_accounts_equity_once_a_day(tmp_path):
    seed_target(tmp_path)
    paper, _ = paper_with(ROUTES, trading=False)
    etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=False)
    etf_sleeve.rebalance(tmp_path, paper, "2026-10-23", send=False)
    etf_sleeve.rebalance(tmp_path, paper, "2026-10-24", send=False)
    rows = runner.read_log(runner.folder(tmp_path, etf_sleeve.RULE), "equity.jsonl")
    assert [r["date"] for r in rows] == ["2026-10-23", "2026-10-24"]


def test_tracking_compares_growth_with_the_simulated_etf_account_over_the_same_dates(tmp_path):
    assert etf_sleeve.track(tmp_path) is None
    snapshot(tmp_path, etf_sleeve.RULE, [("2026-10-23", 250.0), ("2026-10-26", 255.0)])
    snapshot(tmp_path, etf_sleeve.SOURCE, [("2026-10-23", 10000.0), ("2026-10-26", 10200.0)])
    found = etf_sleeve.track(tmp_path)
    assert found.alpaca == pytest.approx(0.02)
    assert found.model == pytest.approx(0.02)
    assert found.gap == pytest.approx(0.0)
    assert not found.off
    assert etf_sleeve.Tracking("a", "b", 0.05, 0.02).off
    assert not etf_sleeve.Tracking("a", "b", 0.04, 0.02).off


def test_tracking_without_the_models_dates_has_no_gap_and_the_text_says_so(tmp_path):
    snapshot(tmp_path, etf_sleeve.RULE, [("2026-10-23", 250.0), ("2026-10-26", 255.0)])
    found = etf_sleeve.track(tmp_path)
    assert found.model is None
    assert found.gap is None
    assert not found.off
    assert "simulated diversifier-etf account n/a" in etf_sleeve.tracking_text(found)
    assert "fewer than two" in etf_sleeve.tracking_text(None)
    flagged = etf_sleeve.tracking_text(etf_sleeve.Tracking("a", "b", 0.05, 0.0))
    assert "gap +5.00 points" in flagged
    assert "OFF" in flagged


def test_the_track_command_exits_one_only_when_the_accounts_have_drifted(tmp_path, capsys):
    assert lab(tmp_path, "paper", "alpaca-track") == 0
    snapshot(tmp_path, etf_sleeve.RULE, [("2026-10-23", 250.0), ("2026-10-26", 262.5)])
    snapshot(tmp_path, etf_sleeve.SOURCE, [("2026-10-23", 10000.0), ("2026-10-26", 10000.0)])
    assert lab(tmp_path, "paper", "alpaca-track") == 1
    assert "OFF" in capsys.readouterr().out


def test_sending_needs_the_account_to_be_named(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(alpaca.KEY_ENV, "k")
    monkeypatch.setenv(alpaca.SECRET_ENV, "s")
    monkeypatch.delenv(alpaca.ACCOUNT_ENV, raising=False)
    seed_target(tmp_path)
    fake(monkeypatch)
    assert lab(tmp_path, "paper", "etf-orders", "--send") == 2
    assert alpaca.ACCOUNT_ENV in capsys.readouterr().err
