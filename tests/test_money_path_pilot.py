"""Boundaries and exact outputs in the pilot tools that mutation testing showed no other test pinned down.

Each test names a mistake a one-character change would introduce and asserts the exact number, message or
row the pilot should produce, so a flipped comparison or a swapped sign cannot pass.
"""

from datetime import UTC, datetime

import pandas as pd
import pytest
from test_paper_pilot import closes_table, decision, deposit, fill, frame, guard_check, status

from lab.errors import LabError
from lab.paper import pilot, runner

PRICES = {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}


def state(*, equity=250.0, peak=250.0, day_start=None, qty=None, day_flow=0.0):
    day_start = equity if day_start is None else day_start
    held = pilot.Holdings(0.0, {"BTC-USD": 0.0, "ETH-USD": 0.0, "SOL-USD": 0.0} | (qty or {}), equity)
    return pilot.Status(equity, equity, peak, day_start, held, PRICES, day_flow)


def day(text):
    return pd.Timestamp(text, tz="UTC")


# --- holdings and the log


def test_holdings_exclude_an_event_at_the_cut_and_cope_with_a_log_written_out_of_order():
    late_first = [deposit(100.0, "2026-09-22T00:00:00+00:00"), deposit(50.0, "2026-09-20T00:00:00+00:00")]
    assert pilot.holdings(late_first, day("2026-09-22")).cash == 50.0  # the cut itself is excluded
    assert pilot.holdings(late_first, day("2026-09-22T00:00:01")).cash == 150.0
    assert pilot.holdings(late_first, day("2026-09-21")).deposited == 50.0  # the later line does not hide it


def test_a_position_of_exactly_the_float_epsilon_is_still_a_position():
    held = pilot.holdings([deposit(1000.0), fill(qty=pilot.EPS, price=1.0)])
    assert held.qty["BTC-USD"] == pilot.EPS
    assert pilot.holdings([deposit(1000.0), fill(qty=pilot.EPS / 2, price=1.0)]).qty["BTC-USD"] == 0.0


def record(tmp_path, **event):
    return pilot.record(tmp_path, {"time": "2026-10-02T00:00:00+00:00", **event})


def seeded(tmp_path, cash=100.0, btc=0.0):
    record(tmp_path, kind="deposit", usd=cash + btc * 100.0, time="2026-10-01T00:00:00+00:00")
    if btc:
        record(tmp_path, **fill(qty=btc, price=100.0, time="2026-10-01T01:00:00+00:00"))


def test_a_sell_may_take_exactly_what_is_held_and_not_more_than_the_slack_allows(tmp_path):
    seeded(tmp_path, cash=0.0, btc=1.0)
    record(tmp_path, **fill(side="sell", qty=1.0 + pilot.EPS, price=100.0))  # held plus the slack: allowed
    with pytest.raises(LabError, match="only"):
        record(tmp_path, **fill(side="sell", qty=0.01, price=100.0))  # nothing left


def test_a_sell_of_the_whole_position_is_allowed(tmp_path):
    seeded(tmp_path, cash=0.0, btc=1.0)
    assert record(tmp_path, **fill(side="sell", qty=1.0, price=100.0))["side"] == "sell"


def test_a_buy_must_cover_its_fee_within_a_cent(tmp_path):
    seeded(tmp_path, cash=100.0)
    with pytest.raises(LabError, match="costs more"):
        record(tmp_path, **fill(qty=1.0, price=99.5, fee=1.0))  # 100.50 against 100.00 held
    with pytest.raises(LabError, match="costs more"):
        record(tmp_path, **fill(qty=1.0, price=100.0, fee=0.5))
    assert record(tmp_path, **fill(qty=1.0, price=100.0, fee=0.01))["fee"] == 0.01  # exactly cash + 0.01


def test_a_withdrawal_may_take_the_cash_held_within_a_cent_and_no_more(tmp_path):
    seeded(tmp_path, cash=100.0)
    with pytest.raises(LabError, match="withdrawal at most"):
        record(tmp_path, kind="withdrawal", usd=100.5)
    with pytest.raises(LabError, match="withdrawal at most"):
        record(tmp_path, kind="withdrawal", usd=101.5)
    assert record(tmp_path, kind="withdrawal", usd=100.01)["usd"] == 100.01


def test_a_deposit_may_be_smaller_than_a_dollar_but_not_zero_or_negative(tmp_path):
    assert record(tmp_path, kind="deposit", usd=0.5)["usd"] == 0.5
    for usd in (0.0, -1.0):
        with pytest.raises(LabError, match="positive amount"):
            record(tmp_path, kind="deposit", usd=usd)


def test_a_fill_with_a_bad_number_is_refused_with_the_reason(tmp_path):
    seeded(tmp_path, cash=100.0)
    with pytest.raises(
        LabError, match=r"^fill: quantity and price must be positive and the fee not negative$"
    ):
        record(tmp_path, **fill(qty=0.0))
    with pytest.raises(
        LabError, match=r"^fill: quantity and price must be positive and the fee not negative$"
    ):
        record(tmp_path, **fill(fee=-1.0))


# --- the daily candles, flows and the value index


def test_a_restated_candle_for_the_same_day_keeps_the_first():
    both = pd.concat([frame({"2026-09-20": 100.0, "2026-09-21": 101.0}), frame({"2026-09-20": 999.0})])
    table = pilot.daily_closes({"BTC-USD": both})
    assert table["BTC-USD"].tolist() == [100.0, 101.0]
    assert table.index.is_unique


def test_empty_series_are_floats():
    assert pilot.equity_path([], closes_table([1.0], [1.0])).dtype == float
    assert pilot.flows_by_day([]).dtype == float
    assert pilot.nav_path(pd.Series(dtype=float), pilot.flows_by_day([])).dtype == float
    assert pilot.model_returns([], closes_table([1.0, 2.0], [1.0, 2.0])).dtype == float


def test_flows_net_deposits_and_withdrawals_by_day():
    events = [
        deposit(100.0, "2026-09-20T01:00:00+00:00"),
        {"kind": "withdrawal", "time": "2026-09-20T05:00:00+00:00", "usd": 30.0},
        {"kind": "withdrawal", "time": "2026-09-21T05:00:00+00:00", "usd": 20.0},
        fill(time="2026-09-21T06:00:00+00:00"),
    ]
    flows = pilot.flows_by_day(events)
    assert flows.to_dict() == {day("2026-09-20"): 70.0, day("2026-09-21"): -20.0}


def test_the_value_index_removes_each_days_flow_from_its_growth():
    days = pd.date_range("2026-09-20", periods=3, tz="UTC")
    path = pd.Series([100.0, 120.0, 90.0], index=days)
    flows = pd.Series({days[2]: -10.0})  # 10 was withdrawn on the third day
    nav = pilot.nav_path(path, flows)
    assert nav.tolist() == pytest.approx([1.0, 1.2, 1.2 * (90.0 + 10.0) / 120.0])
    assert nav.index.equals(days)


def test_the_day_basis_with_history_removes_todays_flow():
    path = pd.Series([200.0], index=[day("2026-10-20")])
    nav = pd.Series([1.5], index=[day("2026-10-20")])
    basis = pilot.day_basis(path, nav, 230.0, 20.0)
    assert basis.day_start == 200.0
    assert basis.day_flow == 20.0
    assert basis.nav_now == pytest.approx(1.5 * (230.0 - 20.0) / 200.0)
    assert basis.levels == pytest.approx([basis.nav_now, 1.5])


def test_the_day_basis_uses_history_even_when_the_last_day_was_a_few_cents():
    path = pd.Series([0.5], index=[day("2026-10-20")])
    nav = pd.Series([1.0], index=[day("2026-10-20")])
    assert pilot.day_basis(path, nav, 0.6, 0.0).nav_now == pytest.approx(1.2)


def test_the_first_day_basis_is_what_was_deposited_that_day():
    empty = pd.Series(dtype=float)
    assert pilot.day_basis(empty, empty, 255.0, 250.0) == pilot.Basis(250.0, 0.0, 1.02, [1.02, 1.0])
    assert pilot.day_basis(empty, empty, 255.0, 0.0) == pilot.Basis(255.0, 0.0, 1.0, [1.0, 1.0])
    assert pilot.day_basis(empty, empty, 255.0, -5.0) == pilot.Basis(255.0, 0.0, 1.0, [1.0, 1.0])
    small = pilot.day_basis(empty, empty, 0.6, 0.5)  # a deposit under a dollar
    assert (small.day_start, small.nav_now) == (0.5, pytest.approx(1.2))
    zero_day = pd.Series([0.0], index=[day("2026-10-20")])
    assert pilot.day_basis(zero_day, zero_day, 5.0, 0.0) == pilot.Basis(5.0, 0.0, 1.0, [1.0, 1.0])


def test_a_reset_restarts_the_peak_on_its_own_day_and_a_dead_account_has_no_peak_to_divide_by():
    closes = closes_table([100.0, 150.0, 90.0, 90.0], [10.0] * 4)
    events = [
        deposit(100.0, "2026-09-20T01:00:00+00:00"),
        fill(qty=1.0, price=100.0, time="2026-09-20T02:00:00+00:00"),
    ]
    events.append({"kind": "reset", "time": "2026-09-21T09:00:00+00:00"})  # the day of the 150 close
    today = status(events, closes, {"BTC-USD": 90.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, today="2026-09-23")
    assert today.peak == pytest.approx(150.0)  # the reset day's own level still counts
    wiped = status(events, closes, {"BTC-USD": 0.0, "ETH-USD": 10.0, "SOL-USD": 50.0}, today="2026-09-23")
    assert (wiped.equity, wiped.peak) == (0.0, 0.0)
    assert pilot.drawdown(wiped) == 0.0


def test_drawdown_and_day_return_with_a_peak_or_a_start_below_a_dollar():
    assert pilot.drawdown(state(equity=0.25, peak=0.5)) == pytest.approx(0.5)
    assert pilot.drawdown(state(equity=0.25, peak=0.0)) == 0.0
    assert pilot.day_return(state(equity=1.0, day_start=0.5)) == pytest.approx(1.0)
    assert pilot.day_return(state(equity=1.0, day_start=0.0)) == 0.0


# --- the model and the tracking gap


def test_a_decision_without_a_product_trades_none_of_it():
    closes = closes_table([100.0, 110.0], [10.0, 20.0])
    only_btc = {
        "date": "2026-09-21",
        "scale": 1.0,
        "guard": None,
        "members": {"a": {"BTC-USD": 1.0}},
    }
    assert pilot.model_returns([only_btc], closes).tolist() == pytest.approx([0.1])


def rising(days=31, step=1.01):
    return closes_table([100.0 * step**i for i in range(days)], [10.0] * days)


def model_every_day(closes, btc):
    return [decision(f"{d:%Y-%m-%d}", btc=btc, eth=0.0, scale=1.0) for d in closes.index[1:]]


def test_the_gap_compares_the_last_twenty_eight_days_of_a_cash_pilot_with_the_model():
    closes = rising()
    events = [deposit(250.0, "2026-09-20T12:00:00+00:00")]
    gap = pilot.tracking_gap(events, closes, model_every_day(closes, btc=1.5))  # a book of 1.0 in BTC
    assert gap == pytest.approx(-(1.01**28 - 1.0))


def test_the_gap_measures_a_pilot_that_holds_coin_from_the_start_of_the_window():
    closes = rising()
    events = [
        deposit(250.0, "2026-09-20T12:00:00+00:00"),
        fill(qty=2.5, price=100.0, time="2026-09-20T13:00:00+00:00"),
    ]
    gap = pilot.tracking_gap(events, closes, model_every_day(closes, btc=0.0))
    assert gap == pytest.approx(1.01**28 - 1.0)


def test_a_history_of_two_days_is_enough_and_one_is_not():
    two = closes_table([100.0, 110.0], [10.0, 10.0])
    events = [deposit(250.0, "2026-09-20T12:00:00+00:00")]
    gap = pilot.tracking_gap(events, two, [decision("2026-09-21", btc=1.5, eth=0.0, scale=1.0)])
    assert gap == pytest.approx(-0.1)
    assert pilot.tracking_gap(events, two.iloc[:1], []) is None


def test_cash_inside_the_window_makes_the_plain_return_not_comparable():
    closes = rising()
    decisions = model_every_day(closes, btc=1.5)
    base = [deposit(250.0, "2026-09-20T12:00:00+00:00")]
    start_of_window = "2026-09-22T00:00:00+00:00"  # 29 rows end on 2026-10-20
    assert pilot.tracking_gap([*base, deposit(10.0, start_of_window)], closes, decisions) is None
    assert pilot.tracking_gap([*base, deposit(10.0, "2026-10-20T23:59:59+00:00")], closes, decisions) is None
    before = deposit(10.0, "2026-09-21T23:59:59+00:00")
    assert pilot.tracking_gap([*base, before], closes, decisions) is not None
    for after in ("2026-10-21T00:00:00+00:00", "2026-10-21T12:00:00+00:00"):
        assert pilot.tracking_gap([*base, deposit(10.0, after)], closes, decisions) is not None


def test_a_cash_event_that_is_second_in_the_log_still_counts():
    closes = rising()
    events = [deposit(250.0, "2026-09-20T12:00:00+00:00"), deposit(10.0, "2026-10-10T00:00:00+00:00")]
    assert pilot.tracking_gap(events, closes, model_every_day(closes, btc=1.5)) is None


def test_a_model_with_no_days_in_the_window_is_not_comparable():
    closes = rising()
    events = [deposit(250.0, "2026-09-20T12:00:00+00:00")]
    assert (
        pilot.tracking_gap(events, closes, [decision("2026-09-21")]) is None
    )  # only a day before the window


# --- the order sheet


def book_state(equity, btc_qty=0.0, eth_qty=0.0, cash=None):
    cash = equity - btc_qty * 100.0 - eth_qty * 10.0 if cash is None else cash
    held = pilot.Holdings(cash, {"BTC-USD": btc_qty, "ETH-USD": eth_qty, "SOL-USD": 0.0}, equity)
    return pilot.Status(equity, equity, equity, equity, held, PRICES)


def sheet(status_, book):
    return [(o.product, o.side, o.notional) for o in pilot.order_sheet(status_, book, guard_check())]


def test_an_order_of_exactly_the_minimum_goes_out_and_a_smaller_one_does_not():
    assert sheet(book_state(50.0), {"BTC-USD": 0.2}) == [("BTC-USD", "buy", 10.0)]
    assert sheet(book_state(50.0), {"BTC-USD": 0.19}) == []


def test_an_order_of_exactly_the_band_goes_out():
    assert sheet(book_state(1000.0), {"BTC-USD": 0.02}) == [("BTC-USD", "buy", 20.0)]
    assert sheet(book_state(1000.0), {"BTC-USD": 0.0199}) == []


def test_a_flatten_sells_a_dollar_but_a_tiny_target_is_not_a_flatten():
    assert sheet(book_state(100.0, btc_qty=0.01, cash=99.0), {}) == [("BTC-USD", "sell", 1.0)]
    assert sheet(book_state(100.0, btc_qty=0.0099, cash=99.01), {}) == []
    # a target of 90 cents against 5 dollars held is a trim, not a flatten, and a trim needs ten dollars
    assert sheet(book_state(90.0, btc_qty=0.05, cash=85.0), {"BTC-USD": 0.01}) == []


def test_a_product_inside_the_band_does_not_stop_the_others():
    rows = sheet(book_state(250.0, btc_qty=1.5, cash=100.0), {"BTC-USD": 0.6, "ETH-USD": 0.1})
    assert rows == [("ETH-USD", "buy", 25.0)]


def test_sells_come_before_buys():
    rows = sheet(book_state(250.0, eth_qty=10.0, cash=150.0), {"BTC-USD": 0.4})
    assert rows == [("ETH-USD", "sell", 100.0), ("BTC-USD", "buy", 100.0)]


def test_a_sell_is_never_more_than_the_position():
    held = book_state(250.0, btc_qty=1.0, cash=150.0)
    assert sheet(held, {"BTC-USD": -0.5}) == [("BTC-USD", "sell", 100.0)]


def test_the_guard_is_told_halted_at_exactly_the_stop_limits():
    assert (
        pilot.guard_state(state(equity=80.0, peak=100.0))["halted"] is True
    )  # 1 - 80/100 is 0.19999999999999996
    assert pilot.guard_state(state(equity=80.1, peak=100.0))["halted"] is False
    assert pilot.guard_state(state(equity=97.0, day_start=100.0, peak=100.0))["halted"] is True
    assert pilot.guard_state(state(equity=97.1, day_start=100.0, peak=100.0))["halted"] is False


# --- the stop rules


def alerts(status_=None, gap=None, extras=(False, False)):
    return pilot.alerts_of(status_ or state(), gap, extras)


def test_a_drawdown_of_exactly_twenty_percent_stops_and_ten_reviews():
    stop = alerts(state(equity=80.0, peak=100.0))
    assert stop == [
        pilot.Alert("stop", "drawdown", "20.0% below the peak: flat and stop until the owner decides")
    ]
    assert alerts(state(equity=90.0, peak=100.0)) == [
        pilot.Alert("review", "drawdown", "10.0% below the peak: review")
    ]
    assert not alerts(state(equity=90.1, peak=100.0))
    assert [a.level for a in alerts(state(equity=79.0, peak=100.0))] == [
        "stop"
    ]  # a stop is not also a review


def test_a_three_percent_day_stops_with_its_message():
    assert alerts(state(equity=97.0, peak=97.0, day_start=100.0)) == [
        pilot.Alert("stop", "daily loss", "-3.00% today: flat for the rest of the UTC day")
    ]
    assert not alerts(state(equity=97.1, peak=97.1, day_start=100.0))


def test_the_tracking_stop_is_strictly_above_two_points_either_way():
    assert not alerts(gap=0.02)
    assert not alerts(gap=-0.02)
    assert alerts(gap=0.0201) == [
        pilot.Alert("stop", "tracking", "+2.01% against the model over 28 days (limit 2%)")
    ]
    assert alerts(gap=-0.05)[0].message == "-5.00% against the model over 28 days (limit 2%)"


def test_the_data_and_idle_rules_have_their_levels_and_words():
    assert alerts(extras=(True, False)) == [
        pilot.Alert("stop", "data", "no closed daily bar by 02:00 UTC, or no swarm decision today")
    ]
    assert alerts(extras=(False, True)) == [
        pilot.Alert("review", "idle", "orders pending and no fill for 3 days")
    ]


def stale(hour, minute=0, decisions=True, bars=("2026-10-20", "2026-10-20")):
    closes = pd.DataFrame(
        {"BTC-USD": [100.0], "ETH-USD": [10.0], "SOL-USD": [50.0]},
        index=pd.DatetimeIndex([bars[0]], tz="UTC"),
    )
    closes.loc[pd.Timestamp(bars[1], tz="UTC"), "ETH-USD"] = 10.0
    closes = closes.sort_index()
    log = [decision("2026-10-21")] if decisions else []
    return pilot.data_is_stale(closes, log, datetime(2026, 10, 21, hour, minute, tzinfo=UTC))


def test_data_is_checked_from_two_oclock_utc_and_not_before():
    assert stale(1, 59, decisions=False) is False
    assert stale(2, 0, decisions=False) is True
    assert stale(2, 30, decisions=False) is True
    assert stale(2, 30) is False
    assert stale(3, 0, bars=("2026-10-19", "2026-10-19")) is True  # the newest bar is two days old


def test_the_clock_is_read_in_utc_whatever_zone_it_arrives_in():
    closes = closes_table([100.0] * 31, [10.0] * 31)
    log = [decision("2026-10-21")]
    chicago = pd.Timestamp("2026-10-20 21:30", tz="America/Chicago")  # 02:30 UTC on the 21st
    assert pilot.data_is_stale(closes, log, chicago.to_pydatetime()) is False
    assert pilot.data_is_stale(closes, [], chicago.to_pydatetime()) is True
    early = pd.Timestamp("2026-10-20 20:30", tz="America/Chicago")  # 01:30 UTC: too early to check
    assert pilot.data_is_stale(closes, [], early.to_pydatetime()) is False


def test_orders_wait_too_long_after_more_than_three_days_without_a_fill():
    order = [pilot.Order("BTC-USD", "buy", 50.0, 0.5, 100.0, True, "ok")]
    now = datetime(2026, 10, 21, 0, 0, tzinfo=UTC)
    quiet = [deposit(250.0, "2026-10-18T00:00:00+00:00")]
    assert pilot.idle_too_long(quiet, order, now) is False  # exactly three days
    assert pilot.idle_too_long(quiet, order, datetime(2026, 10, 21, 0, 1, tzinfo=UTC)) is True
    assert pilot.idle_too_long([deposit(250.0, "2026-10-20T00:00:00+00:00")], order, now) is False
    assert pilot.idle_too_long([], order, now) is True
    assert pilot.idle_too_long(quiet, [], now) is False
    recent = [*quiet, fill(time="2026-10-20T00:00:00+00:00")]
    assert pilot.idle_too_long(recent, order, now) is False  # the fill, not the deposit, is the last activity


def test_the_cost_of_a_fill_is_the_move_against_the_reference_plus_the_fee():
    buy = fill(price=100.2, ref=100.0, fee=0.1)
    sell = fill(side="sell", price=99.8, ref=100.0, fee=0.0)
    assert pilot.realised_cost_bps([buy]) == pytest.approx(1e4 * (0.002 + 0.1 / 100.2))
    assert pilot.realised_cost_bps([sell]) == pytest.approx(20.0)  # sold 20 bps under the sheet price
    assert pilot.realised_cost_bps([fill(price=99.8, ref=100.0)]) == pytest.approx(-20.0)  # a better buy
    assert pilot.realised_cost_bps([deposit(), fill(ref=None)]) is None


# --- the text the owner reads

PILOT_REPORT = """# Pilot account

| measure | value |
|---|---|
| equity (USD) | 250 |
| net deposits (USD) | 250 |
| profit (USD) | 0 |
| cash (USD) | 150 |
| below the peak | 0.1667 |
| return today | 0.04167 |
| fills | 1 |
| tracking gap to the model (28 days) | 0.0123 |
| mean realised cost per fill (bps) | 29.98 |

## Holdings

| product | quantity | USD |
|---|---|---|
| BTC-USD | 1 | 100 |
| ETH-USD | 0 | 0 |
| SOL-USD | 0 | 0 |"""


def test_the_pilot_report_is_exact():
    held = pilot.Holdings(150.0, {"BTC-USD": 1.0, "ETH-USD": 0.0, "SOL-USD": 0.0}, 250.0)
    now = pilot.Status(250.0, 250.0, 300.0, 240.0, held, PRICES)
    events = [
        deposit(250.0, "2026-10-01T00:00:00+00:00"),
        fill(qty=1.0, price=100.2, fee=0.1, ref=100.0, time="2026-10-02T00:00:00+00:00"),
    ]
    assert pilot.pilot_text(now, events, 0.0123) == PILOT_REPORT
    bare = pilot.pilot_text(now, [deposit(250.0)], None)
    assert "| fills | 0 |" in bare
    assert "| tracking gap to the model (28 days) | n/a |" in bare
    assert "| mean realised cost per fill (bps) | n/a |" in bare


ORDER_SHEET = """# Pilot order sheet

Equity 250.00 (cash 150.00); decision 2026-10-21.

| product | side | USD | quantity | price | allowed |
|---|---|---|---|---|---|
| BTC-USD | sell | 50.00 | 0.50000000 | 100.00 | yes |
| ETH-USD | buy | 25.00 | 2.50000000 | 10.00 | NO: halted |

Place each order by hand, then record it with `lab paper fill`."""

EMPTY_SHEET = """# Pilot order sheet

**The newest swarm decision is dated 2026-10-20, not 2026-10-21.**

Equity 250.00 (cash 150.00); decision 2026-10-20, guard fired: flat.

No orders: the pilot is inside the band.

Place each order by hand, then record it with `lab paper fill`."""


def test_the_order_sheet_is_exact():
    held = pilot.Holdings(150.0, {"BTC-USD": 1.0, "ETH-USD": 0.0, "SOL-USD": 0.0}, 250.0)
    now = pilot.Status(250.0, 250.0, 300.0, 240.0, held, PRICES)
    orders = [
        pilot.Order("BTC-USD", "sell", 50.0, 0.5, 100.0, True, "ok"),
        pilot.Order("ETH-USD", "buy", 25.0, 2.5, 10.0, False, "halted"),
    ]
    assert pilot.orders_text(now, orders, decision("2026-10-21"), "2026-10-21") == ORDER_SHEET
    fired = decision("2026-10-20", guard="fired")
    assert pilot.orders_text(now, [], fired, "2026-10-21") == EMPTY_SHEET
    assert "guard fired" not in pilot.orders_text(now, [], decision("2026-10-21"), "2026-10-21")


def test_the_log_is_appended_under_the_pilot_folder(tmp_path):
    seeded(tmp_path)
    assert (runner.folder(tmp_path, pilot.RULE) / "fills.jsonl").exists()


def test_a_missing_swarm_decision_says_what_to_run(tmp_path):
    with pytest.raises(LabError, match=r"^no swarm decision yet: run `lab paper run --account all` first$"):
        pilot.book_for(tmp_path)
