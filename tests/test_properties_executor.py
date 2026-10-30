"""Laws of the executor over random decisions, prices and balances (Hypothesis).

A second run the same day places and logs nothing, whatever the book; a placed buy never exceeds the
single-order or the daily limit and is never dust; every client id is logged once. The world is the fake
exchange of test_execution.py with a fresh folder per example.
"""

from hypothesis import given, settings
from hypothesis import strategies as st
from test_execution import NOW, closes, decision, guard, world

from lab.execution import executor
from lab.paper import pilot

SETTINGS = settings(max_examples=40, deadline=None, derandomize=True)
exposures = st.floats(min_value=0.0, max_value=1.5, allow_nan=False)
cases = st.tuples(
    exposures,
    exposures,
    st.floats(min_value=0.0, max_value=1.0, allow_nan=False),
    st.floats(min_value=92.0, max_value=108.0, allow_nan=False),  # near the 100 close, so prices are trusted
    st.floats(min_value=9.2, max_value=10.8, allow_nan=False),
    st.floats(min_value=50.0, max_value=1000.0, allow_nan=False),
)


def fresh(tmp_path_factory, cash, btc_price, eth_price):
    root = tmp_path_factory.mktemp("exec")
    broker = world(root, cash=cash)
    broker.price["BTC-USD"], broker.price["ETH-USD"] = btc_price, eth_price
    return root, broker


def run(root, broker, btc, eth, scale):
    inputs = {
        "root": root,
        "broker": broker,
        "closes": closes(),
        "decision": decision(btc=btc, eth=eth, scale=scale),
        "guard": guard(),
        "now": NOW,
    }
    return executor.run_once(executor.Run(**inputs))


@SETTINGS
@given(cases)
def test_a_second_run_the_same_day_is_a_no_op_whatever_the_book(tmp_path_factory, case):
    btc, eth, scale, btc_price, eth_price, cash = case
    root, broker = fresh(tmp_path_factory, cash, btc_price, eth_price)
    first = run(root, broker, btc, eth, scale)
    sent, logged = len(broker.requests), len(executor.executions(root))
    again = run(root, broker, btc, eth, scale)
    assert again.records == []
    assert len(broker.requests) == sent
    assert len(executor.executions(root)) == logged
    assert again.status == first.status


@SETTINGS
@given(cases)
def test_placed_buys_respect_the_single_order_and_daily_limits_and_are_never_dust(tmp_path_factory, case):
    btc, eth, scale, btc_price, eth_price, cash = case
    root, broker = fresh(tmp_path_factory, cash, btc_price, eth_price)
    report = run(root, broker, btc, eth, scale)
    limits = executor.Limits()
    buys = [r for r in report.records if r["side"] == "buy" and r["status"] == "placed"]
    for record in buys:
        assert record["notional"] <= limits.max_order * cash + 1e-9
        assert record["notional"] >= pilot.MIN_ORDER
    assert sum(r["notional"] for r in buys) <= limits.max_daily * cash + 1e-9
    ids = [r["client_id"] for r in executor.executions(root)]
    assert len(ids) == len(set(ids))
    assert len(broker.requests) == len([r for r in report.records if r["status"] == "placed"])
