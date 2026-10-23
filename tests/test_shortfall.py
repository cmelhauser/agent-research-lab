"""The pilot's shortfall report: fee and slippage, missed orders, the gate and the command."""

import pytest
from conftest import lab
from test_execution import FakeBroker
from test_execution_cli import paper, world
from test_paper_pilot import deposit, fill

from lab.paper import runner, shortfall


def priced(side="buy", **changes):
    return fill(
        **{"side": side, "price": 100.2, "ref": 100.0, "fee": 0.1, "time": "2026-10-22T12:00:00+00:00"}
        | changes
    )


def test_a_buy_above_the_sheet_and_a_sell_below_it_are_slippage_and_the_fee_is_per_dollar_traded():
    costs = shortfall.fill_costs([priced(), priced("sell", price=99.8, fee=0.0)])
    assert costs[0] == pytest.approx((1e4 * 0.1 / 100.2, 20.0))
    assert costs[1] == pytest.approx((0.0, 20.0))
    better = shortfall.fill_costs([priced(price=99.9)])
    assert better[0][1] == pytest.approx(-10.0)


def test_fills_without_a_sheet_price_and_other_events_are_left_out():
    events = [deposit(250.0), fill(ref=None), fill(ref=0.0), priced()]
    assert len(shortfall.fill_costs(events)) == 1


def test_a_placed_live_order_with_no_same_day_fill_is_missed_and_a_dry_or_rejected_one_is_not_counted():
    events = [priced(time="2026-10-22T12:00:00+00:00")]
    done = {"date": "2026-10-22", "product": "BTC-USD", "side": "buy", "status": "placed", "dry": False}
    executions = [
        done,
        {**done, "side": "sell"},  # placed, never filled
        {**done, "product": "ETH-USD"},  # placed, never filled
        {**done, "date": "2026-10-21"},  # placed the day before, no fill that day
        {**done, "status": "rejected"},
        {**done, "dry": True},
    ]
    assert shortfall.missed_orders(events, executions) == (4, 3)
    assert shortfall.missed_orders([], []) == (0, 0)


def test_the_rolling_cost_uses_only_the_last_window_of_fills():
    old = [priced(price=101.0, fee=0.0) for _ in range(3)]  # 100 bps each
    new = [priced(price=100.1, fee=0.0) for _ in range(2)]  # 10 bps each
    found = shortfall.shortfall([deposit(250.0), *old, *new], [], None, window=2)
    assert found.rolling_cost_bps == pytest.approx(10.0)
    assert found.slippage_bps == pytest.approx((300 + 20) / 5)
    assert found.fee_bps == pytest.approx(0.0)
    assert found.cost_bps == pytest.approx(64.0)
    assert (found.fills, found.priced) == (5, 5)
    assert not found.over_limit


def test_the_gate_trips_above_twice_the_model_and_not_at_it():
    at = shortfall.shortfall([priced(price=100.6, fee=0.0)], [], None)  # exactly 60 bps
    assert at.rolling_cost_bps == pytest.approx(60.0)
    assert not at.over_limit
    over = shortfall.shortfall([priced(price=100.61, fee=0.0)], [], None)
    assert over.over_limit
    nothing = shortfall.shortfall([deposit(250.0)], [], 0.01)
    assert nothing.cost_bps is None
    assert nothing.rolling_cost_bps is None
    assert not nothing.over_limit
    assert nothing.gap == 0.01


def test_the_text_has_every_row_and_the_right_verdict():
    events = [deposit(250.0), priced(price=100.1, fee=0.0)]
    done = {"date": "2026-10-22", "product": "BTC-USD", "side": "buy", "status": "placed", "dry": False}
    text = shortfall.shortfall_text(shortfall.shortfall(events, [done], 0.0123))
    assert "| fills / with a sheet price | 1 / 1 |" in text
    assert "| model cost per side (bps) | 30 |" in text
    assert "| orders placed / with no same-day fill | 1 / 0 |" in text
    assert "| tracking gap to the model (28 days) | 0.0123 |" in text
    assert "within the gate's limit" in text
    bad = shortfall.shortfall_text(shortfall.shortfall([priced(price=101.0, fee=0.0)], [], None))
    assert "more than 2x the model's" in bad
    empty = shortfall.shortfall_text(shortfall.shortfall([], [], None))
    assert "Too few priced fills" in empty
    assert "| mean cost per fill (bps) | n/a |" in empty


def test_the_command_reads_the_logs_and_exits_one_when_the_gate_trips(tmp_path, monkeypatch, capsys):
    broker = FakeBroker()
    world(tmp_path, monkeypatch, broker)  # a deposit, closes and a swarm decision
    assert paper(tmp_path, "shortfall") == 0
    assert "Too few priced fills" in capsys.readouterr().out
    runner.append(runner.folder(tmp_path, "pilot"), "fills.jsonl", priced(price=101.0, fee=0.0, qty=0.5))
    assert paper(tmp_path, "shortfall") == 1
    assert "gate G1" in capsys.readouterr().out
    assert lab(tmp_path / "empty", "paper", "shortfall") == 2
