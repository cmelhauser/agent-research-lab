"""Boundaries and accounting in the executor that mutation testing showed no other test pinned down.

Each test names a mistake a one-character change would introduce (`<` for `<=`, `=` for `+=`, `break` for
`continue`, a dropped filter) and asserts the exact number or message the money path should produce.
"""

import pandas as pd
import pytest
from test_execution import NOW, PRICES, FakeBroker, closes, guard, holding, run, world
from test_paper_pilot import closes_table, decision, deposit, fill

from lab.execution import executor
from lab.execution.broker import Balances, BrokerFill, DryRunBroker, OrderRequest
from lab.paper import pilot, runner


def log(tmp_path, record):
    runner.append(runner.folder(tmp_path, pilot.RULE), executor.LOG, record)


def prior(client_id, **changes):
    return {
        "client_id": client_id,
        "date": "2026-10-21",
        "status": "placed",
        "side": "buy",
        "notional": 100.0,
        "dry": False,
        **changes,
    }


class Unfiltered(FakeBroker):
    """An exchange whose fill list ignores the start time, as a window of trades can."""

    def fills(self, since):
        self.since = since
        return list(self.fill_list)


def exchange_fill(fill_id, time, qty=0.5, order_id=None):
    return BrokerFill(fill_id, time, "BTC-USD", "buy", qty, 100.0, 0.0, order_id)


# --- sync_fills


def test_sync_skips_fills_before_the_deposit_but_keeps_one_at_the_same_instant(tmp_path):
    broker = Unfiltered(cash=250.0)
    runner.append(
        runner.folder(tmp_path, pilot.RULE), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
    )
    broker.fill_list = [
        exchange_fill("old", "2026-09-30T23:59:59+00:00"),
        exchange_fill("same", "2026-10-01T00:00:00+00:00"),
    ]
    assert executor.sync_fills(tmp_path, broker) == 1
    assert [e["id"] for e in pilot.events_of(tmp_path) if e.get("id")] == ["same"]


def test_sync_counts_every_new_fill_and_records_a_repeated_id_once(tmp_path):
    broker = Unfiltered(cash=250.0)
    runner.append(
        runner.folder(tmp_path, pilot.RULE), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
    )
    broker.fill_list = [
        exchange_fill("a", "2026-10-02T00:00:00+00:00", qty=0.25),
        exchange_fill("b", "2026-10-02T01:00:00+00:00", qty=0.25),
        exchange_fill("a", "2026-10-02T00:00:00+00:00", qty=0.25),
    ]
    assert executor.sync_fills(tmp_path, broker) == 2
    assert len([e for e in pilot.events_of(tmp_path) if e.get("id")]) == 2


def test_sync_asks_from_the_chronologically_newest_exchange_fill_whatever_its_offset(tmp_path):
    broker = Unfiltered(cash=250.0)
    folder = runner.folder(tmp_path, pilot.RULE)
    runner.append(folder, "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00"))
    # 05:00+05:00 is midnight UTC: older than 01:00 UTC, although it sorts later as text
    for fill_id, time in (("a", "2026-10-02T05:00:00+05:00"), ("b", "2026-10-02T01:00:00+00:00")):
        runner.append(folder, "fills.jsonl", fill(id=fill_id, time=time, qty=0.1, source="exchange"))
    executor.sync_fills(tmp_path, broker)
    assert broker.since == "2026-10-02T01:00:00+00:00"


# --- mismatch and the price checks

BTC_ONE = [deposit(250.0), fill(qty=1.0, price=100.0)]


def test_a_cash_gap_just_over_the_tolerance_is_a_mismatch_and_one_at_it_is_not():
    small = [deposit(250.0)]
    assert "cash" in executor.mismatch(small, Balances(248.5, {}), PRICES)  # 1.5 against a tolerance of 1.25
    exact = [deposit(100.0)]
    assert executor.mismatch(exact, Balances(99.0, {}), PRICES) is None  # exactly the 1.0 floor


def test_the_tolerance_grows_with_the_account():
    assert executor.mismatch([deposit(1000.0)], Balances(996.0, {}), PRICES) is None  # 0.5% of 1000 is 5


def test_a_coin_gap_exactly_at_the_tolerance_is_not_a_mismatch():
    events = [deposit(200.0), fill(product="ETH-USD", qty=25.0, price=4.0)]
    prices = {"BTC-USD": 100.0, "ETH-USD": 4.0, "SOL-USD": 50.0}
    at = Balances(
        100.0, {"BTC-USD": 0.0, "ETH-USD": 24.75, "SOL-USD": 0.0}
    )  # a gap of exactly 1.0 against 1.0
    assert executor.mismatch(events, at, prices) is None
    over = Balances(100.0, {"BTC-USD": 0.0, "ETH-USD": 24.7, "SOL-USD": 0.0})
    assert "ETH-USD" in executor.mismatch(events, over, prices)


def test_the_mismatch_message_gives_both_quantities_and_a_missing_coin_counts_as_zero():
    held = Balances(150.0, {"BTC-USD": 0.5, "ETH-USD": 0.0, "SOL-USD": 0.0})
    assert executor.mismatch(BTC_ONE, held, PRICES) == "BTC-USD: log 1.00000000, exchange 0.50000000"
    assert executor.mismatch(BTC_ONE, Balances(150.0, {}), PRICES) == (
        "BTC-USD: log 1.00000000, exchange 0.00000000"
    )
    assert executor.mismatch(BTC_ONE, Balances(100.0, held.qty), PRICES) == (
        "cash: log 150.00, exchange 100.00"
    )


def test_a_price_must_be_a_positive_number():
    assert executor.unusable_price({"BTC-USD": 0.5}) is None
    assert executor.unusable_price({"BTC-USD": 0.0}) == "BTC-USD price 0.0 is not usable"
    assert "not usable" in executor.unusable_price({"ETH-USD": float("nan")})
    assert "not usable" in executor.unusable_price({"BTC-USD": 1.0, "ETH-USD": -1.0, "SOL-USD": 50.0})


def test_a_quote_is_compared_with_the_last_close_not_an_earlier_one():
    table = closes_table([50.0] * 30 + [100.0], [10.0] * 31)
    assert executor.doubtful_price({"BTC-USD": 110.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, table) is None
    assert executor.doubtful_price({"BTC-USD": 130.0}, table) is None  # a 30% move is allowed
    message = executor.doubtful_price({"BTC-USD": 131.0}, table)
    assert message == "BTC-USD price 131.0 is more than 30% from the last close"
    assert executor.doubtful_price({"BTC-USD": 69.0}, table) is not None  # and so is a fall


def test_a_product_with_no_close_cannot_be_called_doubtful():
    table = closes_table([100.0] * 31, [10.0] * 31).drop(columns="ETH-USD")
    assert executor.doubtful_price({"ETH-USD": 999.0}, table) is None
    assert executor.doubtful_price({"XRP-USD": 999.0}, table) is None


# --- the run's notes and what it hands the order step


def test_a_normal_run_notes_nothing_but_the_sync(tmp_path):
    report = run(tmp_path, world(tmp_path))
    assert report.notes == ["synced 0 new fill(s)"]  # no "idle" review and no stop note


def test_the_flatten_notes_say_which_switch_tripped(tmp_path):
    killed = run(tmp_path, holding(tmp_path), halt=True)
    assert "going flat: kill switch" in killed.notes
    broker = holding(tmp_path / "s")
    broker.price["BTC-USD"] = 70.0
    assert "going flat: a stop rule is tripped" in run(tmp_path / "s", broker).notes


def test_the_stop_notes_are_exact_and_join_every_problem(tmp_path):
    assert run(tmp_path, FakeBroker()).notes[-1] == (
        "STOP: the log has no deposit: record it with `lab paper fill --deposit`"
    )
    off = world(tmp_path / "b", cash=100.0)
    off.price["BTC-USD"] = 200.0
    report = run(tmp_path / "b", off)
    assert report.notes[-1] == (
        "STOP: balances do not match the log (cash: log 250.00, exchange 100.00); "
        "record any deposit or withdrawal; BTC-USD price 200.0 is more than 30% from the last close"
    )


def test_a_flatten_through_problems_says_so_and_sizes_from_the_exchange(tmp_path, monkeypatch):
    broker = holding(tmp_path)
    broker.qty["BTC-USD"] = 1.0
    broker.cash = 150.0
    seen = {}
    real = executor.place_all

    def spy(run_, status, orders, book, today):
        seen["holdings"], seen["book"] = status.holdings, book
        return real(run_, status, orders, book, today)

    monkeypatch.setattr(executor, "place_all", spy)
    report = run(tmp_path, broker, halt=True, decision=decision("2026-10-20"))
    assert seen["holdings"].cash == 150.0
    assert seen["holdings"].qty["BTC-USD"] == 1.0
    assert seen["holdings"].deposited == 250.0
    assert seen["book"] == {}
    (note,) = [n for n in report.notes if n.startswith("sell-only")]
    assert note.startswith("sell-only from the exchange's balances: balances do not match the log (")
    assert "; record any deposit or withdrawal; the newest swarm decision is dated 2026-10-20" in note


# --- placing orders


def test_a_placed_order_is_logged_with_what_was_sent(tmp_path):
    broker = world(tmp_path)
    report = run(tmp_path, broker)
    first = report.records[0]
    assert first["message"] == "ok"
    assert first["order_id"] == "id-1"
    assert first["limit"] == pytest.approx(99.98)
    sent = broker.requests[0]
    assert (sent.product, sent.side, sent.client_id) == ("BTC-USD", "buy", "2026-10-21-BTC-USD-buy")
    assert sent.qty == pytest.approx(0.625)
    assert sent.post_only is True
    refused = world(tmp_path / "r", accept=False)
    bad = run(tmp_path / "r", refused).records[0]
    assert (bad["status"], bad["message"], bad["order_id"]) == ("rejected", "post-only would cross", "id-1")
    assert bad["limit"] == pytest.approx(99.98)


def test_an_unknown_outcome_keeps_the_limit_it_tried(tmp_path):
    class Down(FakeBroker):
        """An exchange that resets every order."""

        def place(self, request):
            raise executor.LabError("reset")

    broker = Down(cash=250.0)
    runner.append(
        runner.folder(tmp_path, pilot.RULE), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
    )
    record = run(tmp_path, broker).records[0]
    assert record["status"] == "unknown"
    assert record["message"] == "the exchange call failed (reset); outcome unknown"
    assert record["limit"] == pytest.approx(99.98)


def test_only_todays_live_placed_buys_use_up_the_daily_total(tmp_path):
    broker = world(tmp_path)
    for record in (
        prior("y-1", date="2026-10-20"),  # yesterday
        prior("x-rej", status="rejected"),  # refused by the exchange
        prior("x-ref", status="refused"),  # refused by our own limits
        prior("x-sell", side="sell"),  # a sell adds no risk
        prior("x-dry", dry=True),  # a dry run is not money
    ):
        log(tmp_path, record)
    report = run(tmp_path, broker, limits=executor.Limits(max_order=1.0, max_daily=0.8))
    assert [r["notional"] for r in report.records] == pytest.approx([150.0, 25.0])


def test_a_buy_placed_by_an_earlier_run_counts_and_each_new_one_adds_to_it(tmp_path):
    broker = world(tmp_path)
    log(tmp_path, prior("x-buy", notional=50.0))
    report = run(tmp_path, broker, limits=executor.Limits(max_order=1.0, max_daily=0.85))
    assert [r["notional"] for r in report.records] == pytest.approx([150.0, 12.5])  # 212.5 - 50 - 150


def test_orders_that_did_not_get_placed_leave_the_whole_daily_total(tmp_path):
    broker = world(tmp_path, accept=False)
    report = run(tmp_path, broker, limits=executor.Limits(max_order=1.0, max_daily=0.1))
    assert [r["notional"] for r in report.records] == pytest.approx([25.0, 25.0])
    assert {r["status"] for r in report.records} == {"rejected"}


def test_an_order_already_handled_does_not_hold_back_the_others(tmp_path):
    broker = world(tmp_path)
    first = run(tmp_path, broker, decision=decision(btc=0.9, eth=0.0, scale=1.0))
    assert [r["product"] for r in first.records] == ["BTC-USD"]
    second = run(tmp_path, broker)  # the swarm now also wants ETH; BTC's id is done
    assert [r["product"] for r in second.records] == ["ETH-USD"]
    assert len(broker.requests) == 2


def test_the_allowance_messages_and_amounts(tmp_path):
    state = pilot.Status(
        40.0,
        40.0,
        40.0,
        40.0,
        pilot.Holdings(40.0, {"BTC-USD": 0.0, "ETH-USD": 0.0, "SOL-USD": 0.0}, 40.0),
        PRICES,
    )
    now = executor.Run(tmp_path, FakeBroker(), closes(), decision(), guard(), NOW)

    def order(side="buy", notional=10.0, product="BTC-USD", allowed=True):
        return pilot.Order(product, side, notional, notional / 100.0, 100.0, allowed, "ok")

    assert executor.allowance(now, state, order(allowed=False), 0.0) == (
        0.0,
        "the order guard blocked it (ok)",
    )
    assert executor.allowance(now, state, order(product="XRP-USD"), 0.0) == (
        0.0,
        "XRP-USD is not on the product list",
    )
    assert executor.allowance(now, state, order("sell", 500.0), 19.0) == (500.0, None)
    assert executor.allowance(now, state, order(), 0.0) == (10.0, None)  # exactly the 10-dollar minimum
    assert executor.allowance(now, state, order(), 10.5) == (
        0.0,
        "no allowance left today (single-order and daily limits)",
    )
    assert executor.allowance(now, state, order(notional=4.0), 0.0) == (
        0.0,
        "no allowance left today (single-order and daily limits)",
    )


def test_the_run_is_given_utc_dates_when_the_clock_is_in_another_zone(tmp_path):
    late = pd.Timestamp("2026-10-21 22:30", tz="America/Chicago")  # 03:30 UTC on the 22nd
    broker = world(tmp_path)
    report = run(
        tmp_path,
        broker,
        now=late.to_pydatetime(),
        decision=decision("2026-10-22", btc=0.9, eth=0.3, scale=1.0),
        closes=closes_table([100.0] * 32, [10.0] * 32),
    )
    assert report.status == "ok"
    assert report.records[0]["date"] == "2026-10-22"


def test_the_dry_run_broker_passes_the_start_time_through_and_names_the_order():
    inner = FakeBroker()
    dry = DryRunBroker(inner)
    dry.fills("2026-10-02T00:00:00+00:00")
    assert inner.since == "2026-10-02T00:00:00+00:00"
    placed = dry.place(OrderRequest("BTC-USD", "buy", 0.5, 99.0, "c1", True))
    assert placed.order_id == "dry-c1"
    assert placed.message == "dry run: buy 0.50000000 BTC-USD at 99.00 post_only=True"


def test_a_sync_with_no_deposit_says_how_to_record_one(tmp_path):
    with pytest.raises(executor.LabError) as caught:
        executor.sync_fills(tmp_path, FakeBroker())
    assert str(caught.value) == (
        "the pilot has no events yet: record the deposit with `lab paper fill --deposit USD`"
    )
