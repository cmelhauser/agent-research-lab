"""The SOL satellite: a capped share of equity driven by the sol-trend rule, not by the swarm's vote."""

import pytest
from test_execution import run, world
from test_paper_pilot import decision

from lab.execution.broker import BrokerFill
from lab.paper import pilot, runner


def sol_log(tmp_path, *rows):
    for date, target in rows:
        runner.append(
            runner.folder(tmp_path, pilot.SOL_RULE), "equity.jsonl", {"date": date, "target": target}
        )


def swarm_log(tmp_path, *decisions):
    for item in decisions:
        runner.append(runner.folder(tmp_path, "swarm"), "decisions.jsonl", item)


def with_sol(weight, **kwargs):
    return {**decision(btc=0.9, eth=0.3, scale=1.0, **kwargs), "sleeves": {"SOL-USD": weight}}


def test_the_satellite_is_ten_percent_of_equity_times_the_rules_exposure():
    assert pilot.SOL_CAP == 0.10


def test_the_book_adds_the_satellite_and_scales_it_with_the_rest():
    book = pilot.crypto_book({**with_sol(0.08), "scale": 0.5})
    assert book["SOL-USD"] == pytest.approx(0.04)
    assert book["BTC-USD"] == pytest.approx(0.3)  # (0.9 + 0.9) / 3 members, then times the 0.5 scale
    assert pilot.crypto_book({**with_sol(0.08), "scale": 0.5}, scaled=False)["SOL-USD"] == pytest.approx(0.08)
    assert pilot.crypto_book({**with_sol(0.08), "guard": "fired"}) == {}
    assert "SOL-USD" not in pilot.crypto_book(decision(btc=0.9, eth=0.3, scale=1.0))


def test_the_rules_exposure_is_clamped_and_a_day_without_a_row_has_no_satellite(tmp_path):
    sol_log(tmp_path, ("2026-10-18", 0.8), ("2026-10-19", 1.7), ("2026-10-20", -0.4))
    days = [decision(f"2026-10-{d}") for d in (18, 19, 20, 21)]
    weights = [d["sleeves"]["SOL-USD"] for d in pilot.with_sleeves(tmp_path, days)]
    assert weights == pytest.approx([0.08, 0.10, 0.0, 0.0])
    assert pilot.with_sleeves(tmp_path / "none", [decision("2026-10-21")])[0]["sleeves"] == {"SOL-USD": 0.0}


def test_book_for_reads_the_swarm_and_the_sol_trend_log(tmp_path):
    swarm_log(tmp_path, decision("2026-10-21", btc=0.9, eth=0.3, scale=1.0))
    sol_log(tmp_path, ("2026-10-21", 0.5))
    book, latest = pilot.book_for(tmp_path)
    assert book["SOL-USD"] == pytest.approx(0.05)
    assert latest["sleeves"] == {"SOL-USD": pytest.approx(0.05)}
    assert pilot.book_for(tmp_path, scaled=False)[0]["SOL-USD"] == pytest.approx(0.05)


def test_the_executor_buys_the_satellite_at_its_cap_and_sells_it_when_the_rule_is_off(tmp_path):
    broker = world(tmp_path)
    report = run(tmp_path, broker, decision=with_sol(0.08))
    sol = next(r for r in report.records if r["product"] == "SOL-USD")
    assert sol["notional"] == pytest.approx(20.0)  # 8% of 250
    assert (sol["side"], sol["status"], sol["client_id"]) == ("buy", "placed", "2026-10-21-SOL-USD-buy")
    assert broker.requests[-1].product == "SOL-USD"
    held = world(tmp_path / "h", cash=150.0, qty={"BTC-USD": 0.0, "ETH-USD": 0.0, "SOL-USD": 2.0})
    held.fill_list = [BrokerFill("s1", "2026-10-02T00:00:00+00:00", "SOL-USD", "buy", 2.0, 50.0, 0.0)]
    off = run(tmp_path / "h", held, decision=with_sol(0.0))
    sells = [r for r in off.records if r["product"] == "SOL-USD"]
    assert [(r["side"], r["status"]) for r in sells] == [("sell", "placed")]
    assert sells[0]["notional"] == pytest.approx(100.0)


def test_a_satellite_on_a_coin_the_swarm_also_holds_adds_to_it():
    book = pilot.crypto_book({**decision(btc=0.9, eth=0.3, scale=1.0), "sleeves": {"BTC-USD": 0.05}})
    assert book["BTC-USD"] == pytest.approx(0.65)  # (0.9 + 0.9) / 3 plus the satellite
