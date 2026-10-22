"""The own-capital pilot tools: fill log, equity path, order sheet, report and stop rules."""

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest
from conftest import lab
from fakes import FakeClient

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.errors import LabError
from lab.paper import cli, pilot, runner
from lab.paper.sol import DATASET as SOL_DAILY
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY

GUARD = Path(__file__).parent / "fixtures" / "rules_guard_v2_reference.py"
NOW = datetime(2026, 10, 21, 10, 20, tzinfo=UTC)
KEY = ["product", "granularity", "event_time"]
START = pd.Timestamp("2026-09-20", tz="UTC")


def frame(close_by_day: dict[str, float], product="BTC-USD") -> pd.DataFrame:
    days = pd.to_datetime(list(close_by_day), utc=True)
    close = list(close_by_day.values())
    return pd.DataFrame(
        {
            EVENT_TIME: utc(days),
            AVAILABLE_AT: utc(days) + pd.Timedelta(days=1),
            "product": product,
            "granularity": 86400,
            "open": close,
            "high": close,
            "low": close,
            "close": close,
            "volume": 1.0,
        }
    )


def path_of(prices: list[float], first="2026-09-20") -> dict[str, float]:
    return {f"{pd.Timestamp(first) + pd.Timedelta(days=i):%Y-%m-%d}": p for i, p in enumerate(prices)}


def closes_table(btc: list[float], eth: list[float], sol: list[float] | None = None) -> pd.DataFrame:
    sol = sol or [50.0] * len(btc)
    return pilot.daily_closes(
        {
            "BTC-USD": frame(path_of(btc)),
            "ETH-USD": frame(path_of(eth), "ETH-USD"),
            "SOL-USD": frame(path_of(sol), "SOL-USD"),
        }
    )


def deposit(usd=1000.0, time="2026-09-20T12:00:00+00:00"):
    return {"kind": "deposit", "time": time, "usd": usd}


def fill(**changes):
    return {
        "kind": "fill",
        "time": "2026-09-21T12:00:00+00:00",
        "product": "BTC-USD",
        "side": "buy",
        "qty": 1.0,
        "price": 100.0,
        "fee": 0.0,
        "ref": None,
        **changes,
    }


def decision(date="2026-10-21", btc=1.0, eth=0.5, guard=None, scale=0.5):
    return {
        "date": date,
        "scale": scale,
        "guard": guard,
        "members": {
            "incumbent": {"BTC-USD": btc},
            "shadow": {"BTC-USD": btc, "ETH-USD": eth},
            "etf": {"SPY": 1.0},
        },
        "book": {},
    }


def status(events, closes, prices, today="2026-10-21"):
    return pilot.status_of(events, closes, prices, pd.Timestamp(today, tz="UTC"))


def guard_check():
    return pilot.load_guard(GUARD)


# --- the log, holdings and validation


def test_holdings_follow_deposits_withdrawals_and_fills():
    events = [
        deposit(1000.0),
        fill(qty=2.0, price=100.0, fee=1.0),
        fill(side="sell", qty=1.0, price=120.0, fee=0.5),
    ]
    held = pilot.holdings(events)
    assert held.qty["BTC-USD"] == 1.0
    assert held.cash == pytest.approx(1000 - 201 + 119.5)
    assert held.deposited == 1000.0
    events.append({"kind": "withdrawal", "time": "2026-09-22T00:00:00+00:00", "usd": 100.0})
    assert pilot.holdings(events).deposited == 900.0
    early = pilot.holdings(events, pd.Timestamp("2026-09-21T00:00:00+00:00"))
    assert early.qty["BTC-USD"] == 0.0
    assert pilot.value(held, {"BTC-USD": 130.0, "ETH-USD": 1.0, "SOL-USD": 50.0}) == pytest.approx(
        held.cash + 130.0
    )


def test_record_validates_every_kind_of_event(tmp_path):
    with pytest.raises(LabError, match="costs more"):
        pilot.record(tmp_path, fill(qty=1.0, price=100.0))
    pilot.record(tmp_path, deposit(1000.0))
    with pytest.raises(LabError, match="product must be"):
        pilot.record(tmp_path, fill(product="DOGE-USD"))
    with pytest.raises(LabError, match="product must be"):
        pilot.record(tmp_path, fill(side="short"))
    with pytest.raises(LabError, match="positive"):
        pilot.record(tmp_path, fill(qty=0.0))
    with pytest.raises(LabError, match="positive"):
        pilot.record(tmp_path, fill(fee=-1.0))
    with pytest.raises(LabError, match="but only"):
        pilot.record(tmp_path, fill(side="sell", qty=1.0))
    assert pilot.record(tmp_path, fill(qty=2.0, price=100.0))["qty"] == 2.0
    pilot.record(tmp_path, fill(side="sell", qty=1.0, price=110.0))
    with pytest.raises(LabError, match="positive amount"):
        pilot.record(tmp_path, {"kind": "deposit", "time": "2026-09-22T00:00:00+00:00", "usd": 0.0})
    with pytest.raises(LabError, match="at most the cash"):
        pilot.record(tmp_path, {"kind": "withdrawal", "time": "2026-09-22T00:00:00+00:00", "usd": 5000.0})
    pilot.record(tmp_path, {"kind": "withdrawal", "time": "2026-09-22T00:00:00+00:00", "usd": 10.0})
    assert len(pilot.events_of(tmp_path)) == 4


# --- equity, drawdown and the day's move


def test_the_equity_path_marks_end_of_day_holdings_at_the_close():
    closes = closes_table([100.0, 100.0, 110.0, 90.0], [10.0, 10.0, 10.0, 10.0])
    assert pilot.equity_path([], closes).empty
    events = [
        deposit(1000.0, "2026-09-21T00:00:00+00:00"),
        fill(qty=5.0, price=100.0, time="2026-09-22T06:00:00+00:00"),
    ]
    path = pilot.equity_path(events, closes)
    assert path.round(2).tolist() == [1000.0, 1050.0, 950.0]  # 09-21 cash only, then 5 BTC at 110 and 90


def test_status_peak_day_start_drawdown_and_day_return():
    closes = closes_table([100.0, 110.0, 90.0], [10.0, 10.0, 10.0])
    events = [deposit(1000.0), fill(qty=5.0, price=100.0, time="2026-09-20T13:00:00+00:00")]
    now = status(events, closes, {"BTC-USD": 85.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, today="2026-09-23")
    assert now.peak == pytest.approx(1050.0)
    assert now.day_start == pytest.approx(950.0)
    assert pilot.drawdown(now) == pytest.approx(1 - 925.0 / 1050.0)
    assert pilot.day_return(now) == pytest.approx(925.0 / 950.0 - 1)
    first = status(events, closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, today="2026-09-20")
    assert first.day_start == first.equity  # no day closed before the pilot's first day
    broke = pilot.Status(0.0, 0.0, 0.0, 0.0, pilot.Holdings(0.0, {}, 0.0), {})
    assert pilot.drawdown(broke) == 0.0
    assert pilot.day_return(broke) == 0.0


# --- the book, the model and tracking


def test_crypto_book_averages_members_and_flattens_when_the_guard_fired():
    assert pilot.crypto_book(decision(), scaled=False) == {
        "BTC-USD": pytest.approx(2.0 / 3),
        "ETH-USD": pytest.approx(0.5 / 3),
    }
    assert pilot.crypto_book(decision())["BTC-USD"] == pytest.approx(1.0 / 3)
    assert pilot.crypto_book(decision(guard="fired")) == {}


def test_model_returns_apply_the_book_to_the_days_move():
    closes = closes_table([100.0, 110.0, 99.0], [10.0, 10.0, 10.0])
    got = pilot.model_returns([decision("2026-09-21", btc=1.0, eth=0.0), decision("2026-09-30")], closes)
    assert list(got.index) == [pd.Timestamp("2026-09-21", tz="UTC")]  # a decision with no bars is skipped
    assert got.iloc[0] == pytest.approx(0.10 / 3)  # the book is (1 + 1) / 3 members, times the 0.5 scale


def test_tracking_gap_compares_the_pilot_with_the_model_and_skips_what_is_not_comparable():
    closes = closes_table([100.0, 100.0, 110.0, 121.0], [10.0] * 4)
    events = [
        deposit(1000.0, "2026-09-20T00:00:00+00:00"),
        fill(qty=5.0, price=100.0, time="2026-09-20T01:00:00+00:00"),
    ]
    decisions = [
        decision("2026-09-22", btc=1.5, eth=0.0, scale=1.0),
        decision("2026-09-23", btc=1.5, eth=0.0, scale=1.0),
    ]
    gap = pilot.tracking_gap(events, closes, decisions)
    assert gap == pytest.approx(0.105 - 0.21)  # 1000 -> 1105 against two +10% model days
    assert pilot.tracking_gap(events[:1], closes, decisions) == pytest.approx(0.0 - ((1.1 * 1.1) - 1.0))
    assert pilot.tracking_gap([], closes, decisions) is None
    assert pilot.tracking_gap(events, closes, []) is None
    moved = [*events, {"kind": "deposit", "time": "2026-09-22T09:00:00+00:00", "usd": 10.0}]
    assert pilot.tracking_gap(moved, closes, decisions) is None


# --- the guard and the order sheet


def test_load_guard_fails_closed_when_the_file_is_missing(tmp_path):
    with pytest.raises(LabError, match="not found"):
        pilot.load_guard(tmp_path / "nope.py")
    assert (
        guard_check()(pilot.RULES, {}, {"symbol": "BTC-USD", "side": "buy", "notional": 1.0})["allowed"]
        is False
    )


def test_guard_state_halts_on_the_stop_levels():
    closes = closes_table([100.0, 100.0, 100.0], [10.0] * 3)
    events = [deposit(1000.0), fill(qty=10.0, price=100.0)]
    calm = status(events, closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    assert pilot.guard_state(calm)["halted"] is False
    down = status(events, closes, {"BTC-USD": 75.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    assert pilot.guard_state(down)["halted"] is True
    assert pilot.guard_state(down)["positions"]["BTC-USD"] == pytest.approx(750.0)


def sheet_world():
    closes = closes_table([100.0] * 5, [10.0] * 5)
    events = [deposit(1000.0), fill(qty=2.0, price=100.0, time="2026-09-20T13:00:00+00:00")]
    return closes, events


def test_the_order_sheet_trades_to_the_book_inside_the_guard():
    closes, events = sheet_world()
    prices = {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    now = status(events, closes, prices)
    orders = pilot.order_sheet(now, {"BTC-USD": 0.5, "ETH-USD": 0.3}, guard_check())
    assert [(o.product, o.side) for o in orders] == [("BTC-USD", "buy"), ("ETH-USD", "buy")]
    assert orders[0].notional == pytest.approx(300.0)
    assert orders[1].qty == pytest.approx(30.0)
    assert all(o.allowed for o in orders)
    sells = pilot.order_sheet(now, {"BTC-USD": 0.05}, guard_check())
    assert sells[0].side == "sell"
    assert sells[0].notional == pytest.approx(150.0)
    near = pilot.order_sheet(now, {"BTC-USD": 0.21}, guard_check())
    assert near == []  # inside the 2% band
    flat = pilot.order_sheet(now, {}, guard_check())
    assert flat[0].side == "sell"  # flat always trades, band or not
    assert flat[0].notional == pytest.approx(200.0)
    tiny = status([deposit(100.0)], closes, prices)
    assert pilot.order_sheet(tiny, {"BTC-USD": 0.05}, guard_check()) == []  # under the minimum order


def test_the_guard_blocks_a_buy_in_a_halted_account_but_never_a_sell():
    closes, events = sheet_world()
    deep = status(events, closes, {"BTC-USD": 40.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    orders = pilot.order_sheet(deep, {"ETH-USD": 0.5}, guard_check())
    by_side = {o.side: o for o in orders}
    assert by_side["buy"].allowed is False
    assert by_side["buy"].reason == "halted"
    assert by_side["sell"].allowed is True
    assert orders[0].side == "sell"  # sells first


def test_orders_text_covers_stale_empty_and_flat_cases():
    closes, events = sheet_world()
    now = status(events, closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    orders = pilot.order_sheet(now, {"BTC-USD": 0.5}, guard_check())
    text = pilot.orders_text(now, orders, decision("2026-10-20"), "2026-10-21")
    assert "not 2026-10-21" in text
    assert "| BTC-USD | buy |" in text
    quiet = pilot.orders_text(now, [], decision(guard="fired"), "2026-10-21")
    assert "inside the band" in quiet
    assert "guard fired: flat" in quiet
    blocked = pilot.orders_text(
        now, [pilot.Order("BTC-USD", "buy", 1.0, 0.01, 100.0, False, "halted")], decision(), "2026-10-21"
    )
    assert "NO: halted" in blocked


# --- the stop rules


def test_alerts_cover_every_stop_and_review_rule():
    ok = pilot.Status(1000.0, 1000.0, 1000.0, 1000.0, pilot.Holdings(1000.0, {}, 1000.0), {})
    assert not pilot.alerts_of(ok, None, (False, False))
    bad = pilot.Status(750.0, 1000.0, 1000.0, 800.0, pilot.Holdings(750.0, {}, 1000.0), {})
    rules = {a.rule: a.level for a in pilot.alerts_of(bad, 0.05, (True, True))}
    assert rules == {
        "daily loss": "stop",
        "drawdown": "stop",
        "tracking": "stop",
        "data": "stop",
        "idle": "review",
    }
    review = pilot.Status(880.0, 1000.0, 1000.0, 880.0, pilot.Holdings(880.0, {}, 1000.0), {})
    assert [(a.level, a.rule) for a in pilot.alerts_of(review, 0.01, (False, False))] == [
        ("review", "drawdown")
    ]


def test_data_staleness_and_idleness():
    closes = closes_table([100.0] * 31, [10.0] * 31)  # last close 2026-10-20
    decisions = [decision("2026-10-21")]
    assert pilot.data_is_stale(closes, decisions, NOW) is False
    assert (
        pilot.data_is_stale(closes, decisions, datetime(2026, 10, 21, 1, 0, tzinfo=UTC)) is False
    )  # before 02:00
    assert pilot.data_is_stale(closes, [decision("2026-10-20")], NOW) is True
    assert pilot.data_is_stale(closes, [], NOW) is True
    assert pilot.data_is_stale(closes.iloc[:10], decisions, NOW) is True
    assert pilot.data_is_stale(closes.iloc[:0], decisions, NOW) is True
    order = pilot.Order("BTC-USD", "buy", 50.0, 0.5, 100.0, True, "ok")
    old = [deposit(), fill(time="2026-10-10T00:00:00+00:00")]
    recent = [deposit(), fill(time="2026-10-20T00:00:00+00:00")]
    assert pilot.idle_too_long(old, [order], NOW) is True
    assert pilot.idle_too_long(recent, [order], NOW) is False
    assert pilot.idle_too_long(old, [], NOW) is False
    assert (
        pilot.idle_too_long([deposit(time="2026-10-01T00:00:00+00:00")], [order], NOW) is True
    )  # no fill yet
    assert pilot.idle_too_long([], [order], NOW) is True


# --- reports


def test_realised_cost_and_the_pilot_report():
    events = [
        deposit(),
        fill(qty=1.0, price=101.0, fee=0.5, ref=100.0),
        fill(side="sell", qty=1.0, price=99.0, ref=100.0),
        fill(price=100.0),
    ]
    assert pilot.realised_cost_bps(events) == pytest.approx((1e4 * (0.01 + 0.5 / 101.0) + 1e4 * 0.01) / 2)
    assert pilot.realised_cost_bps([deposit()]) is None
    closes = closes_table([100.0] * 5, [10.0] * 5)
    now = status(
        [deposit(), fill(qty=2.0, price=100.0)], closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    )
    text = pilot.pilot_text(now, [deposit(), fill()], None)
    assert "n/a" in text
    assert "## Holdings" in text
    full = pilot.pilot_text(now, events, 0.004)
    assert "0.004" in full


def test_book_for_needs_a_swarm_decision(tmp_path):
    with pytest.raises(LabError, match="no swarm decision"):
        pilot.book_for(tmp_path)
    runner.append(runner.folder(tmp_path, "swarm"), "decisions.jsonl", decision())
    book, latest = pilot.book_for(tmp_path)
    assert latest["date"] == "2026-10-21"
    assert book["BTC-USD"] == pytest.approx(1.0 / 3)
    assert pilot.book_for(tmp_path, scaled=False)[0]["BTC-USD"] == pytest.approx(2.0 / 3)


# --- the commands


def world(tmp_path, ticker=100.0):
    store = Store(tmp_path / "data")
    days = path_of([100.0] * 31)
    store.write(DAILY, frame(days), KEY)
    store.write(ETH_DAILY, frame(days, "ETH-USD"), KEY)
    store.write(SOL_DAILY, frame(days, "SOL-USD"), KEY)
    runner.append(runner.folder(tmp_path, "swarm"), "decisions.jsonl", decision())
    client = FakeClient(lambda url, params: {"price": str(ticker)})
    return store, client


def run(tmp_path, monkeypatch, client, *args):
    monkeypatch.setattr(cli, "make_client", lambda: client)
    monkeypatch.setattr(cli, "now", lambda: NOW)
    return lab(tmp_path, "paper", "--data-dir", str(tmp_path / "data"), *args)


def test_the_commands_record_fills_then_print_the_sheet_the_report_and_the_alerts(
    tmp_path, monkeypatch, capsys
):
    store, client = world(tmp_path)
    assert store.root.exists()
    assert run(tmp_path, monkeypatch, client, "orders", "--guard", str(GUARD)) == 2  # no deposit yet
    assert "no events yet" in capsys.readouterr().err
    assert (
        run(tmp_path, monkeypatch, client, "fill", "--deposit", "250", "--time", "2026-10-15T00:00:00+00:00")
        == 0
    )
    assert (
        run(tmp_path, monkeypatch, client, "fill", "--withdraw", "5", "--time", "2026-10-15T01:00:00+00:00")
        == 0
    )
    assert (
        run(
            tmp_path,
            monkeypatch,
            client,
            "fill",
            "--product",
            "BTC-USD",
            "--side",
            "buy",
            "--qty",
            "1",
            "--price",
            "100",
            "--fee",
            "1",
            "--ref",
            "99.9",
            "--time",
            "2026-10-16T00:00:00+00:00",
        )
        == 0
    )
    assert "recorded" in capsys.readouterr().out
    assert run(tmp_path, monkeypatch, client, "fill", "--product", "BTC-USD") == 2
    assert run(tmp_path, monkeypatch, client, "orders", "--guard", str(GUARD)) == 0
    sheet = capsys.readouterr().out
    assert "# Pilot order sheet" in sheet
    assert "ETH-USD" in sheet
    assert run(tmp_path, monkeypatch, client, "orders", "--guard", str(GUARD), "--unscaled") == 0
    assert run(tmp_path, monkeypatch, client, "pilot") == 0
    assert "# Pilot account" in capsys.readouterr().out
    assert run(tmp_path, monkeypatch, client, "alerts", "--guard", str(GUARD)) == 0
    capsys.readouterr()
    crash = FakeClient(lambda url, params: {"price": "10"})
    assert run(tmp_path, monkeypatch, crash, "alerts", "--guard", str(GUARD)) == 1
    assert "STOP" in capsys.readouterr().out


def test_alerts_say_all_clear_when_nothing_trips(tmp_path, monkeypatch, capsys):
    store, client = world(tmp_path)
    assert store.root.exists()
    runner.append(runner.folder(tmp_path, "swarm"), "decisions.jsonl", decision(btc=0.0, eth=0.0))
    assert (
        run(tmp_path, monkeypatch, client, "fill", "--deposit", "250", "--time", "2026-10-20T00:00:00+00:00")
        == 0
    )
    capsys.readouterr()
    assert run(tmp_path, monkeypatch, client, "alerts", "--guard", str(GUARD)) == 0
    assert "all clear" in capsys.readouterr().out


def test_a_missing_guard_stops_the_sheet(tmp_path, monkeypatch, capsys):
    _, client = world(tmp_path)
    run(tmp_path, monkeypatch, client, "fill", "--deposit", "250")
    assert run(tmp_path, monkeypatch, client, "orders", "--guard", str(tmp_path / "none.py")) == 2
    assert "do not trade without" in capsys.readouterr().err


def test_a_reset_event_restarts_the_peak_and_unknown_kinds_are_refused(tmp_path):
    closes = closes_table([100.0, 110.0, 90.0, 90.0], [10.0] * 4)
    events = [deposit(1000.0), fill(qty=5.0, price=100.0, time="2026-09-20T13:00:00+00:00")]
    prices = {"BTC-USD": 90.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    assert status(events, closes, prices, today="2026-09-24").peak == pytest.approx(1050.0)
    reset = {"kind": "reset", "time": "2026-09-23T00:00:00+00:00"}
    after = status([*events, reset], closes, prices, today="2026-09-24")
    assert after.peak == pytest.approx(950.0)  # only marks from the reset day count
    assert pilot.holdings([*events, reset]).cash == pilot.holdings(events).cash
    pilot.record(tmp_path, deposit(100.0))
    assert pilot.record(tmp_path, reset)["kind"] == "reset"
    with pytest.raises(LabError, match="unknown event kind"):
        pilot.record(tmp_path, {"kind": "gift", "time": "2026-09-23T00:00:00+00:00"})
    moved = [*events, reset]
    assert (
        pilot.tracking_gap(moved, closes, [decision("2026-09-22", scale=1.0)]) is not None
    )  # a reset is not a cash flow


def test_float_residue_from_partial_fills_is_not_a_negative_position():
    events = [deposit(1000.0), fill(qty=0.3, price=100.0)]
    events += [fill(side="sell", qty=0.1, price=100.0), fill(side="sell", qty=0.2, price=100.0)]
    assert pilot.holdings(events).qty["BTC-USD"] == 0.0  # 0.3 - 0.1 - 0.2 is -2.8e-17 in floats
    closes = closes_table([100.0] * 3, [10.0] * 3)
    now = status(events, closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    assert pilot.guard_state(now)["positions"]["BTC-USD"] == 0.0


def test_a_withdrawal_is_not_a_drawdown_and_a_deposit_does_not_hide_a_loss():
    closes = closes_table([100.0] * 4, [10.0] * 4)
    prices = {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    events = [deposit(250.0, "2026-09-20T00:00:00+00:00")]
    taken = [*events, {"kind": "withdrawal", "time": "2026-09-23T00:00:00+00:00", "usd": 60.0}]
    after = status(taken, closes, prices, today="2026-09-24")
    assert after.equity == pytest.approx(190.0)
    assert pilot.drawdown(after) == pytest.approx(0.0)  # money taken out is not a loss
    assert pilot.guard_state(after)["halted"] is False
    topped = [
        *events,
        fill(qty=2.0, price=100.0, time="2026-09-20T01:00:00+00:00"),
        {"kind": "deposit", "time": "2026-09-23T12:00:00+00:00", "usd": 250.0},
    ]
    crash = {"BTC-USD": 90.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    today = status(topped, closes, crash, today="2026-09-23")
    assert pilot.day_return(today) == pytest.approx(
        (250 - 20 + 250 - 250) / 250 - 1
    )  # -8% on yesterday's 250
    assert pilot.day_return(today) < -0.03  # the new deposit does not mask the loss


def test_the_first_days_loss_is_visible():
    closes = closes_table([100.0] * 3, [10.0] * 3)
    events = [
        deposit(250.0, "2026-09-22T00:00:00+00:00"),
        fill(qty=2.0, price=100.0, time="2026-09-22T01:00:00+00:00"),
    ]
    now = status(events, closes, {"BTC-USD": 80.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, today="2026-09-22")
    assert pilot.day_return(now) == pytest.approx(-0.16)  # 250 deposited, 160 + 50 left
    assert pilot.drawdown(now) == pytest.approx(0.16)
    nothing = status(
        [deposit(0.01, "2026-09-22T00:00:00+00:00")],
        closes,
        {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0},
        today="2026-09-23",
    )
    assert nothing.equity == pytest.approx(0.01)


def test_event_times_are_stored_in_utc_and_a_missing_offset_is_taken_as_utc(tmp_path):
    assert pilot.when("2026-10-20T10:00:00") == pd.Timestamp("2026-10-20T10:00:00", tz="UTC")
    assert pilot.when("2026-10-20T12:00:00+02:00") == pd.Timestamp("2026-10-20T10:00:00", tz="UTC")
    stored = pilot.record(tmp_path, deposit(100.0, "2026-10-20T10:00:00"))
    assert stored["time"].endswith("+00:00")
    closes = closes_table([100.0] * 40, [10.0] * 40)
    assert pilot.status_of(
        pilot.events_of(tmp_path),
        closes,
        {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0},
        pd.Timestamp("2026-10-21", tz="UTC"),
    )


def test_a_missing_candle_carries_the_last_close_and_stale_means_any_coin_is_old():
    closes = closes_table([100.0, 100.0, 100.0], [10.0, 10.0, float("nan")])
    events = [
        deposit(250.0, "2026-09-20T00:00:00+00:00"),
        fill(product="ETH-USD", qty=5.0, price=10.0, time="2026-09-20T01:00:00+00:00"),
    ]
    path = pilot.equity_path(events, closes)
    assert path.notna().all()
    assert path.iloc[-1] == pytest.approx(250.0)
    idle = [deposit(250.0, "2026-09-20T00:00:00+00:00")]
    assert pilot.equity_path(idle, closes).notna().all()
    now = datetime(2026, 9, 23, 10, 0, tzinfo=UTC)
    assert pilot.data_is_stale(closes, [decision("2026-09-23")], now) is True  # ETH has no close for 09-22
    full = closes_table([100.0, 100.0, 100.0], [10.0, 10.0, 10.0])
    assert pilot.data_is_stale(full, [decision("2026-09-23")], now) is False


def test_a_flatten_sells_small_positions_that_a_rebalance_would_skip():
    closes = closes_table([100.0] * 5, [10.0] * 5)
    events = [deposit(250.0), fill(qty=0.05, price=100.0, time="2026-09-20T13:00:00+00:00")]  # $5 of BTC
    now = status(events, closes, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0})
    assert pilot.order_sheet(now, {"BTC-USD": 0.01}, guard_check()) == []  # a trim of dust is skipped
    (order,) = pilot.order_sheet(now, {}, guard_check())
    assert order.side == "sell"
    assert order.notional == pytest.approx(5.0)
