"""`lab paper sync` and `lab paper execute`: the environment switches, the read-only sync and the dry run."""

import pytest
from conftest import lab
from test_execution import NOW, FakeBroker
from test_paper_pilot import GUARD, KEY, decision, deposit, frame, path_of

from lab.data.store import Store
from lab.execution.binance_us import BinanceUS
from lab.execution.broker import BrokerFill, DryRunBroker
from lab.paper import cli, runner
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY


def world(tmp_path, monkeypatch, broker, events=True):
    store = Store(tmp_path / "data")
    days = path_of([100.0] * 31)
    store.write(DAILY, frame(days), KEY)
    store.write(ETH_DAILY, frame(path_of([10.0] * 31), "ETH-USD"), KEY)
    runner.append(runner.folder(tmp_path, "swarm"), "decisions.jsonl", decision(btc=0.9, eth=0.3, scale=1.0))
    if events:
        runner.append(
            runner.folder(tmp_path, "pilot"), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
        )
    modes = []
    monkeypatch.setattr(cli, "build_broker", lambda trading: modes.append(trading) or broker)
    monkeypatch.setattr(cli, "now", lambda: NOW)
    return modes


def paper(tmp_path, *args):
    return lab(tmp_path, "paper", "--data-dir", str(tmp_path / "data"), *args)


def test_the_broker_comes_from_the_environment_and_never_from_a_file(monkeypatch):
    monkeypatch.delenv(cli.KEY_ENV, raising=False)
    monkeypatch.delenv(cli.SECRET_ENV, raising=False)
    with pytest.raises(cli.LabError, match="secret store"):
        cli.build_broker(trading=False)
    monkeypatch.setenv(cli.KEY_ENV, "key-123456")
    monkeypatch.setenv(cli.SECRET_ENV, "secret-abcdef")
    broker = cli.build_broker(trading=True)
    assert isinstance(broker, BinanceUS)
    assert broker.trading is True
    assert "secret-abcdef" not in repr(broker.credentials)
    assert cli.build_broker(trading=False).trading is False


def test_sync_records_fills_and_flags_a_balance_that_does_not_match(tmp_path, monkeypatch, capsys):
    broker = FakeBroker(cash=250.0)
    world(tmp_path, monkeypatch, broker, events=False)
    assert paper(tmp_path, "sync") == 2  # no deposit recorded yet
    runner.append(
        runner.folder(tmp_path, "pilot"), "fills.jsonl", deposit(250.0, "2026-10-01T00:00:00+00:00")
    )
    assert paper(tmp_path, "sync") == 0
    assert "balances match" in capsys.readouterr().out
    broker.fill_list = [BrokerFill("f1", "2026-10-02T00:00:00+00:00", "BTC-USD", "buy", 1.0, 100.0, 0.0)]
    assert paper(tmp_path, "sync") == 1  # the fill is recorded, but the exchange still shows all cash
    out = capsys.readouterr().out
    assert "synced 1 new fill" in out
    assert "MISMATCH" in out


def test_execute_is_a_dry_run_unless_both_live_switches_are_set(tmp_path, monkeypatch, capsys):
    broker = FakeBroker()
    modes = world(tmp_path, monkeypatch, broker)
    monkeypatch.delenv(cli.LIVE_ENV, raising=False)
    assert paper(tmp_path, "execute", "--guard", str(GUARD)) == 0
    out = capsys.readouterr().out
    assert "dry run" in out
    assert "placed" in out
    assert not broker.requests
    assert modes == [False]
    assert paper(tmp_path, "execute", "--live", "--guard", str(GUARD)) == 2
    assert "LAB_LIVE_TRADING" in capsys.readouterr().err
    monkeypatch.setenv(cli.LIVE_ENV, "1")
    assert paper(tmp_path, "execute", "--live", "--guard", str(GUARD)) == 0
    assert "LIVE" in capsys.readouterr().out
    assert len(broker.requests) == 2
    assert modes[-1] is True
    assert not isinstance(broker, DryRunBroker)


def test_execute_reports_a_stopped_run_and_needs_a_swarm_decision(tmp_path, monkeypatch, capsys):
    broker = FakeBroker(cash=100.0)  # does not match the logged 250
    world(tmp_path, monkeypatch, broker)
    assert paper(tmp_path, "execute", "--guard", str(GUARD)) == 1
    assert "stopped" in capsys.readouterr().out
    assert paper(tmp_path, "execute", "--halt", "--guard", str(GUARD)) == 1
    empty = tmp_path / "empty"
    world(empty, monkeypatch, FakeBroker())
    (runner.folder(empty, "swarm") / "decisions.jsonl").unlink()
    assert paper(empty, "execute", "--guard", str(GUARD)) == 2
    assert "no swarm decision" in capsys.readouterr().err


def test_the_reset_event_is_recorded_and_the_kill_switch_works_from_the_environment(
    tmp_path, monkeypatch, capsys
):
    broker = FakeBroker()
    world(tmp_path, monkeypatch, broker)
    assert paper(tmp_path, "fill", "--reset", "--time", "2026-10-15T00:00:00+00:00") == 0
    assert "reset" in capsys.readouterr().out
    monkeypatch.setenv("LAB_HALT", "1")
    monkeypatch.delenv(cli.LIVE_ENV, raising=False)
    assert paper(tmp_path, "execute", "--guard", str(GUARD)) == 0
    assert "kill switch" in capsys.readouterr().out
