"""The executor on a fake exchange: fills, reconciliation, limits, stop rules, dry run, idempotency."""

from datetime import UTC, datetime

import pandas as pd
import pytest
from test_paper_pilot import GUARD, closes_table, decision, deposit, fill

from lab.errors import LabError
from lab.execution import executor
from lab.execution.broker import Balances, BrokerFill, DryRunBroker, OrderRequest, Placement
from lab.paper import pilot, runner

NOW = datetime(2026, 10, 21, 10, 20, tzinfo=UTC)
PRICES = {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}


class FakeBroker:
    """An exchange in memory: balances, a fill list, and every request it was sent."""

    def __init__(self, cash=250.0, qty=None, accept=True):
        self.cash, self.qty, self.accept = cash, qty or dict.fromkeys(PRICES, 0.0), accept
        self.price, self.fill_list, self.requests, self.cancelled = dict(PRICES), [], [], 0
        self.since = None

    def balances(self):
        return Balances(self.cash, dict(self.qty))

    def prices(self):
        return dict(self.price)

    def fills(self, since):
        self.since = since
        return [f for f in self.fill_list if since is None or f.time >= since]

    def place(self, request):
        self.requests.append(request)
        return Placement(
            f"id-{len(self.requests)}", self.accept, "ok" if self.accept else "post-only would cross"
        )

    def cancel_all(self):
        return self.cancelled


def guard():
    return pilot.load_guard(GUARD)


def closes():
    return closes_table([100.0] * 31, [10.0] * 31)


def world(tmp_path, **kwargs):
    runner.append(
        runner.folder(tmp_path, pilot.RULE), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
    )
    return FakeBroker(**kwargs)


def run(tmp_path, broker, **kwargs):
    inputs = {
        "root": tmp_path,
        "broker": broker,
        "closes": closes(),
        "decision": decision(btc=0.9, eth=0.3, scale=1.0),
        "guard": guard(),
        "now": NOW,
    }
    return executor.run_once(executor.Run(**{**inputs, **kwargs}))


def test_the_dry_run_broker_reads_through_and_sends_nothing():
    inner = FakeBroker()
    dry = DryRunBroker(inner)
    assert dry.balances().cash == 250.0
    assert dry.prices() == PRICES
    assert dry.fills(None) == []
    placed = dry.place(OrderRequest("BTC-USD", "buy", 0.5, 99.0, "c1", True))
    assert placed.accepted
    assert "dry run" in placed.message
    assert dry.cancel_all() == 0
    assert not inner.requests


def test_sync_records_new_fills_once_and_rejects_one_that_does_not_fit(tmp_path):
    broker = world(tmp_path)
    broker.fill_list = [BrokerFill("f1", "2026-10-02T00:00:00+00:00", "BTC-USD", "buy", 1.0, 100.0, 0.1)]
    assert executor.sync_fills(tmp_path, broker) == 1
    assert executor.sync_fills(tmp_path, broker) == 0
    assert broker.since == "2026-10-02T00:00:00+00:00"
    assert pilot.events_of(tmp_path)[-1]["source"] == "exchange"
    broker.fill_list.append(BrokerFill("f2", "2026-10-03T00:00:00+00:00", "ETH-USD", "sell", 5.0, 10.0, 0.0))
    with pytest.raises(LabError, match="only"):
        executor.sync_fills(tmp_path, broker)


def test_mismatch_names_the_cash_or_coin_that_disagrees():
    events = [deposit(250.0), fill(qty=1.0, price=100.0)]
    ok = Balances(150.0, {"BTC-USD": 1.0, "ETH-USD": 0.0, "SOL-USD": 0.0})
    assert executor.mismatch(events, ok, PRICES) is None
    assert "cash" in executor.mismatch(events, Balances(100.0, ok.qty), PRICES)
    assert "BTC-USD" in executor.mismatch(events, Balances(150.0, {"BTC-USD": 0.5}), PRICES)
    assert "ETH-USD" in executor.mismatch(
        events, Balances(150.0, {"BTC-USD": 1.0, "ETH-USD": 3.0, "SOL-USD": 0.0}), PRICES
    )


@pytest.mark.parametrize(
    ("side", "urgent", "expected"),
    [("buy", False, 99.98), ("sell", False, 100.02), ("buy", True, 101.0), ("sell", True, 99.0)],
    ids=["passive-buy", "passive-sell", "urgent-buy", "urgent-sell"],
)
def test_price_limits_rest_inside_or_cross_the_price(side, urgent, expected):
    assert executor.price_limit(100.0, side, urgent, executor.Limits()) == pytest.approx(expected)


def test_a_normal_run_builds_the_book_in_clamped_post_only_orders(tmp_path):
    broker = world(tmp_path)
    report = run(tmp_path, broker)
    assert report.status == "ok"
    by_product = {r["product"]: r for r in report.records}
    assert by_product["BTC-USD"]["notional"] == pytest.approx(62.5)  # 60% target, clamped to 25% of equity
    assert by_product["ETH-USD"]["notional"] == pytest.approx(25.0)  # 10% target
    assert {r["status"] for r in report.records} == {"placed"}
    assert all(r.post_only for r in broker.requests)
    assert broker.requests[0].limit < 100.0  # a passive buy rests below the price
    assert len(executor.executions(tmp_path)) == 2


def test_a_second_run_the_same_day_places_nothing_twice_and_logs_nothing(tmp_path):
    broker = world(tmp_path)
    run(tmp_path, broker)
    again = run(tmp_path, broker)
    assert again.records == []
    assert len(broker.requests) == 2
    assert len(executor.executions(tmp_path)) == 2


def test_a_flatten_is_not_blocked_by_an_earlier_sell_the_same_day(tmp_path):
    broker = holding(tmp_path)
    first = run(tmp_path, broker, decision=decision(btc=0.0, eth=0.0, scale=1.0))
    assert first.records[0]["client_id"].endswith("-flat")
    assert first.records[0]["client_id"].startswith("2026-10-21-10-")
    trim = holding(tmp_path / "t")
    smaller = run(tmp_path / "t", trim, decision=decision(btc=0.3, eth=0.0, scale=1.0))
    assert smaller.records[0]["client_id"] == "2026-10-21-BTC-USD-sell"  # a trim keeps the daily id
    trim.price["BTC-USD"] = 70.0
    flat = run(tmp_path / "t", trim)  # later the same day a stop rule trips: the flatten still goes out
    assert flat.records[0]["client_id"].endswith("-flat")
    assert len(trim.requests) == 2


def test_the_daily_total_leaves_nothing_for_the_second_order(tmp_path):
    broker = world(tmp_path)
    limits = executor.Limits(max_order=1.0, max_daily=0.3)
    report = run(tmp_path, broker, limits=limits)
    statuses = {r["product"]: r["status"] for r in report.records}
    assert statuses == {"BTC-USD": "placed", "ETH-USD": "refused"}
    assert report.records[0]["notional"] == pytest.approx(75.0)
    assert "no allowance" in report.records[1]["message"]


def test_a_rejected_order_does_not_use_up_the_allowance_and_other_blocks_are_logged(tmp_path):
    broker = world(tmp_path, accept=False)
    report = run(tmp_path, broker)
    assert {r["status"] for r in report.records} == {"rejected"}
    blocked = run(
        tmp_path / "other",
        world(tmp_path / "other"),
        guard=lambda r, s, o: {"allowed": False, "reason": "halted"},
    )
    assert "guard blocked" in blocked.records[0]["message"]
    only_btc = run(
        tmp_path / "third", world(tmp_path / "third"), limits=executor.Limits(products=("BTC-USD",))
    )
    assert {r["product"]: r["status"] for r in only_btc.records} == {
        "BTC-USD": "placed",
        "ETH-USD": "refused",
    }


def holding(tmp_path):
    """The log and the exchange agree on 2 BTC bought at 100 with 50 left in cash."""
    broker = world(tmp_path, cash=50.0, qty={"BTC-USD": 2.0, "ETH-USD": 0.0, "SOL-USD": 0.0})
    broker.fill_list = [BrokerFill("f1", "2026-10-02T00:00:00+00:00", "BTC-USD", "buy", 2.0, 100.0, 0.0)]
    return broker


def test_the_kill_switch_flattens_with_an_unclamped_marketable_order(tmp_path):
    broker = holding(tmp_path)
    report = run(tmp_path, broker, halt=True, limits=executor.Limits(max_order=0.01))
    assert any("kill switch" in n for n in report.notes)
    (record,) = report.records
    assert record["side"] == "sell"
    assert record["notional"] == pytest.approx(200.0)
    request = broker.requests[0]
    assert request.post_only is False
    assert request.limit < 100.0  # a marketable sell crosses below the price


def test_a_tripped_stop_rule_goes_flat_on_its_own(tmp_path):
    broker = holding(tmp_path)
    broker.price["BTC-USD"] = 70.0  # equity 190 against a peak of 250
    report = run(tmp_path, broker)
    assert any("a stop rule is tripped" in n for n in report.notes)
    assert any(n.startswith("stop drawdown") for n in report.notes)
    assert report.records[0]["side"] == "sell"


def test_the_executor_stops_at_the_first_thing_it_cannot_explain(tmp_path):
    no_deposit = FakeBroker()
    assert "no deposit" in run(tmp_path, no_deposit).notes[-1]
    broker = world(tmp_path / "a")
    broker.fill_list = [BrokerFill("f9", "2026-10-02T00:00:00+00:00", "ETH-USD", "sell", 1.0, 10.0, 0.0)]
    assert "does not fit the log" in run(tmp_path / "a", broker).notes[-1]
    off = world(tmp_path / "b", cash=100.0)
    assert "balances do not match" in run(tmp_path / "b", off).notes[-1]
    stale = world(tmp_path / "c")
    report = run(tmp_path / "c", stale, decision=decision("2026-10-20"))
    assert report.status == "stopped"
    assert any("not 2026-10-21" in n for n in report.notes)
    assert report.records == []  # nothing held: a stale decision cannot buy
    assert not stale.requests


def test_leftover_open_orders_are_cancelled_first(tmp_path):
    broker = world(tmp_path)
    broker.cancelled = 2
    assert "cancelled 2" in run(tmp_path, broker).notes[0]


def test_a_dry_run_describes_the_orders_without_sending_any(tmp_path):
    inner = world(tmp_path)
    report = run(tmp_path, DryRunBroker(inner))
    assert all(r["dry"] for r in report.records)
    assert not inner.requests
    assert pd.Timestamp(report.records[0]["time"]).tzinfo is not None


def test_a_dry_run_never_blocks_or_counts_toward_a_live_run(tmp_path):
    inner = world(tmp_path)
    run(tmp_path, DryRunBroker(inner))
    assert run(tmp_path, DryRunBroker(inner)).records  # repeating a dry run shows the orders again
    live = run(tmp_path, inner)
    assert {r["status"] for r in live.records} == {"placed"}
    assert len(inner.requests) == 2


def test_a_stale_decision_cannot_hold_the_kill_off_a_flatten(tmp_path):
    broker = holding(tmp_path)
    report = run(tmp_path, broker, decision=decision("2026-10-20", btc=0.9, eth=0.3, scale=1.0))
    assert report.status == "stopped"  # something is unexplained, so the run is flagged
    assert any("sell-only" in n for n in report.notes)
    (record,) = report.records
    assert record["side"] == "sell"
    assert record["status"] == "placed"
    assert record["notional"] == pytest.approx(200.0)


def test_a_drawdown_stop_works_even_when_the_balances_do_not_match_the_log(tmp_path):
    broker = holding(tmp_path)
    broker.qty["BTC-USD"] = 1.0  # the exchange shows half of what the log says
    broker.cash = 150.0
    broker.price["BTC-USD"] = 72.0  # a 28% fall: the drawdown stop
    report = run(tmp_path, broker)
    assert report.status == "stopped"
    (record,) = report.records
    assert record["side"] == "sell"
    assert record["qty"] == pytest.approx(
        1.0 - 0.0, abs=0.01
    )  # sized from the exchange's one coin, not the log's two
    assert broker.requests[0].qty == pytest.approx(1.0, abs=0.01)


def test_the_kill_switch_works_through_a_mismatch_and_buys_never_do(tmp_path):
    broker = holding(tmp_path)
    broker.qty["BTC-USD"] = 1.0
    broker.cash = 150.0
    report = run(tmp_path, broker, halt=True)
    assert [r["side"] for r in report.records] == ["sell"]
    off = world(tmp_path / "b", cash=100.0)
    assert run(tmp_path / "b", off).records == []  # a mismatch without a stop rule places nothing


def test_a_price_far_from_the_last_close_blocks_buys_but_not_a_flatten(tmp_path):
    broker = world(tmp_path)
    broker.price["BTC-USD"] = 200.0  # double the last close
    report = run(tmp_path, broker)
    assert report.status == "stopped"
    assert report.records == []
    assert any("more than 30%" in n for n in report.notes)
    held = holding(tmp_path / "h")
    held.price["BTC-USD"] = 200.0
    assert run(tmp_path / "h", held, halt=True).records[0]["side"] == "sell"
    zero = world(tmp_path / "z")
    zero.price["ETH-USD"] = 0.0
    assert "not usable" in run(tmp_path / "z", zero).notes[-1]
    assert not zero.requests


def test_the_kill_switch_can_be_a_flag_an_environment_variable_or_a_file(tmp_path, monkeypatch):
    monkeypatch.delenv("LAB_HALT", raising=False)
    assert executor.halt_requested(tmp_path, False) is False
    assert executor.halt_requested(tmp_path, True) is True
    monkeypatch.setenv("LAB_HALT", "1")
    assert executor.halt_requested(tmp_path, False) is True
    monkeypatch.delenv("LAB_HALT")
    path = runner.folder(tmp_path, pilot.RULE)
    path.mkdir(parents=True)
    (path / "HALT").write_text("", encoding="utf-8")
    assert executor.halt_requested(tmp_path, False) is True


def test_sync_ignores_fills_before_the_deposit_and_attaches_the_sheet_price(tmp_path):
    broker = world(tmp_path)
    broker.fill_list = [
        BrokerFill("old", "2026-09-01T00:00:00+00:00", "BTC-USD", "buy", 1.0, 100.0, 0.0, "o0"),
        BrokerFill("f1", "2026-10-02T00:00:00+00:00", "BTC-USD", "buy", 1.0, 100.2, 0.0, "o7"),
    ]
    runner.append(
        runner.folder(tmp_path, pilot.RULE), executor.LOG, {"order_id": "o7", "price": 100.0, "dry": False}
    )
    assert executor.sync_fills(tmp_path, broker) == 1
    assert pilot.events_of(tmp_path)[-1]["ref"] == 100.0
    assert (
        broker.since == "2026-10-01T00:00:00+00:00"
    )  # asked from the deposit, not from the beginning of time
    with pytest.raises(LabError, match="no events yet"):
        executor.sync_fills(tmp_path / "empty", broker)


def test_an_exchange_error_on_one_order_leaves_the_others_going_and_is_not_blindly_retried(tmp_path):
    class Flaky(FakeBroker):
        """An exchange whose BTC orders time out."""

        def place(self, request):
            if request.product == "BTC-USD":
                raise LabError("timeout")
            return super().place(request)

    broker = world(tmp_path)
    flaky = Flaky(cash=broker.cash)
    first = run(tmp_path, flaky)
    statuses = {r["product"]: r["status"] for r in first.records}
    assert statuses == {"BTC-USD": "unknown", "ETH-USD": "placed"}
    assert "outcome unknown" in first.records[0]["message"]
    assert run(tmp_path, flaky).records == []  # an unknown order is left to the next sync and balance check
    refused = FakeBroker(accept=False)
    world(tmp_path / "r")
    run(tmp_path / "r", refused)
    again = run(tmp_path / "r", refused)  # an exchange rejection may be tried again by the next run
    assert {r["status"] for r in again.records} == {"rejected"}


def test_the_tracking_stop_goes_flat_when_the_pilot_drifts_from_the_model(tmp_path):
    days = [100.0 * 1.01**i for i in range(31)]
    rising = closes_table(days, [10.0] * 31)
    broker = world(tmp_path, cash=0.0, qty={"BTC-USD": 2.5, "ETH-USD": 0.0, "SOL-USD": 0.0})
    broker.price["BTC-USD"] = days[-1]
    broker.fill_list = [BrokerFill("f1", "2026-10-01T01:00:00+00:00", "BTC-USD", "buy", 2.5, 100.0, 0.0)]
    flat_model = [decision(f"2026-10-{d:02d}", btc=0.0, eth=0.0, scale=1.0) for d in range(2, 22)]
    report = run(tmp_path, broker, closes=rising, decision=flat_model[-1], history=tuple(flat_model))
    assert any("tracking" in n for n in report.notes)
    assert report.records[0]["side"] == "sell"
