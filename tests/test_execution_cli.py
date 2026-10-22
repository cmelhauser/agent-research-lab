"""`lab paper sync` and `lab paper execute`: the environment switches, the read-only sync and the dry run."""

import pytest
from conftest import lab
from test_binance_us import Response
from test_execution import NOW, FakeBroker
from test_paper_pilot import GUARD, KEY, decision, deposit, frame, path_of

from lab.data.store import Store
from lab.execution.binance_us import BinanceUS
from lab.execution.broker import BrokerFill, DryRunBroker
from lab.paper import cli, runner
from lab.paper.sol import DATASET as SOL_DAILY
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY


def world(tmp_path, monkeypatch, broker, events=True):
    store = Store(tmp_path / "data")
    days = path_of([100.0] * 31)
    store.write(DAILY, frame(days), KEY)
    store.write(ETH_DAILY, frame(path_of([10.0] * 31), "ETH-USD"), KEY)
    store.write(SOL_DAILY, frame(path_of([50.0] * 31), "SOL-USD"), KEY)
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


def test_a_dotenv_file_is_parsed_without_printing_anything(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "# keys\nexport BINANCE_US_API_KEY=\"abc123\"\nBINANCE_US_API_SECRET='s3cr3t'\n\nNOISE\nFOO = bar\n",
        encoding="utf-8",
    )
    assert cli.read_env_file(env) == {
        "BINANCE_US_API_KEY": "abc123",
        "BINANCE_US_API_SECRET": "s3cr3t",
        "FOO": "bar",
    }
    with pytest.raises(cli.LabError, match="not found"):
        cli.read_env_file(tmp_path / "missing")
    assert cli.build_broker(False, {"BINANCE_US_API_KEY": "k", "BINANCE_US_API_SECRET": "s"}).trading is False
    with pytest.raises(cli.LabError, match="secret store"):
        cli.build_broker(False, {})


PING_BODIES = {
    "/api/v3/time": {"serverTime": 1_760_000_000_250},
    "/api/v3/account": {
        "canTrade": True,
        "permissions": ["SPOT"],
        "balances": [
            {"asset": "USDC", "free": "250", "locked": "0"},
            {"asset": "BTC", "free": "0", "locked": "0"},
        ],
    },
    "/api/v3/ticker/price": {"price": "100"},
}


def fake_exchange(monkeypatch, seen_urls=None, seen_keys=None):
    """Point `lab paper ping` at an in-memory exchange, recording the URLs requested and the keys given."""

    def opener(request, **_kwargs):
        if seen_urls is not None:
            seen_urls.append(request.full_url)
        path = request.full_url.split("?")[0].removeprefix("https://api.binance.us")
        return Response(PING_BODIES[path])

    def factory(creds, trading):
        if seen_keys is not None:
            seen_keys.update(key=creds.key, secret=creds.secret)
        return BinanceUS(creds, trading=trading, opener=opener, clock=lambda: 1_760_000_000.0)

    monkeypatch.setattr(cli, "BinanceUS", factory)


def test_ping_reports_the_connection_without_a_secret(tmp_path, monkeypatch, capsys):
    (tmp_path / ".env").write_text(
        "BINANCE_US_API_KEY=key-1234\nBINANCE_US_API_SECRET=secret-5678\n", encoding="utf-8"
    )
    seen = []
    fake_exchange(monkeypatch, seen_urls=seen)
    assert lab(tmp_path, "paper", "ping", "--env-file", ".env") == 0
    out = capsys.readouterr().out
    assert "+250 ms" in out
    assert "account can trade: True; permissions: SPOT" in out
    assert "non-zero balances: USDC 250" in out
    assert "BTC" not in out.split("non-zero balances:")[1].split("\n")[0]
    assert "read connection OK" in out
    assert "key-1234" not in out
    assert "secret-5678" not in out
    assert not any("secret-5678" in url or "key-1234" in url for url in seen)  # the secret only signs


def test_ping_names_the_variables_it_found_but_never_their_values(tmp_path, monkeypatch, capsys):
    (tmp_path / ".env").write_text(
        "BINANCE_KEY=value-aaa\nBINANCE_SECRET=value-bbb\nOTHER=value-ccc\n", encoding="utf-8"
    )
    assert lab(tmp_path, "paper", "ping", "--env-file", ".env") == 2
    err = capsys.readouterr().err
    assert "BINANCE_KEY, BINANCE_SECRET, OTHER" in err
    assert "--key-name" in err
    assert not any(v in err for v in ("value-aaa", "value-bbb", "value-ccc"))
    seen = {}
    fake_exchange(monkeypatch, seen_keys=seen)
    names = ["--key-name", "BINANCE_KEY", "--secret-name", "BINANCE_SECRET"]
    assert lab(tmp_path, "paper", "ping", "--env-file", ".env", *names) == 0
    assert seen == {"key": "value-aaa", "secret": "value-bbb"}
    assert "value-aaa" not in capsys.readouterr().out


def test_ping_without_a_dotenv_file_uses_the_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(cli.KEY_ENV, "env-key-1")
    monkeypatch.setenv(cli.SECRET_ENV, "env-secret-2")
    seen = {}
    fake_exchange(monkeypatch, seen_keys=seen)
    assert lab(tmp_path, "paper", "ping") == 0
    assert seen == {"key": "env-key-1", "secret": "env-secret-2"}
    assert "env-secret-2" not in capsys.readouterr().out
