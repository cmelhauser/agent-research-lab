"""Validation scoring of a trading agent, the dev API and the real ict-crypto-bot package."""

import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fakes import random_bars

from lab.backtest import acceptance
from lab.backtest.engine import Costs
from lab.data.store import EVENT_TIME, Store
from lab.errors import DataError, LabError, LookAheadError
from lab.ledger import Ledger
from lab.research import dev
from lab.research.split import VALIDATION_START
from lab.spec import load_spec

REPO = Path(__file__).resolve().parents[1]
MOMENTUM = '''
import numpy as np


def positions(bars):
    """Follow yesterday's direction."""
    return np.sign(bars["close"].diff()).fillna(0.0)
'''
PEEKING = """
import numpy as np


def positions(bars):
    return np.sign(bars["close"].shift(-1) - bars["close"]).fillna(0.0)
"""


@pytest.fixture
def bridge_store(tmp_path, monkeypatch):
    """Hourly bars spanning the development / validation boundary."""
    store = Store(tmp_path / "data")
    bars = random_bars(5000, start="2022-10-01T00:00Z", freq="1h")
    store.write("binance/spot/klines/BTCUSDT/1h", bars, [EVENT_TIME])
    monkeypatch.setenv("LAB_DATA_DIR", str(store.root))
    return store


def make_agent(tmp_path, source=MOMENTUM):
    agent = tmp_path / "agent"
    (agent / "tools").mkdir(parents=True)
    (agent / "tools" / "strategy.py").write_text(source, encoding="utf-8")
    return agent


def test_audit_source(tmp_path):
    agent = make_agent(tmp_path)
    acceptance.audit_source(agent)
    for bad in (
        "pd.read_parquet('x')",
        "Store(root)",
        "open('f')",
        "import urllib.request",
        "from lab.research.dev import dev_bars",
        "from lab.research import dev\nfull = dev.training_bars('4h')",
        "import pyarrow.parquet as pq\npq.read_table('x')",
        "import pickle",
        "import importlib",
        "from pathlib import Path",
        "from lab.data.store import utc",
    ):
        (agent / "tools" / "extra.py").write_text(bad + "\n", encoding="utf-8")
        with pytest.raises(LookAheadError, match="get bars as an argument"):
            acceptance.audit_source(agent)


DATACLASS_STRATEGY = """
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Settings:
    scale: float = 1.0


def positions(bars):
    return pd.Series(Settings().scale, index=bars.index)
"""


def test_strategies_may_use_dataclasses_with_postponed_annotations(tmp_path):
    agent = make_agent(tmp_path, DATACLASS_STRATEGY)
    bars = random_bars(20)
    assert acceptance.load_strategy(agent)(bars).eq(1.0).all()


def test_strategies_may_import_sibling_modules_and_versions_do_not_collide(tmp_path):
    def agent_with(root, factor):
        source = "from helper import FACTOR\n\n\ndef positions(bars):\n    return bars['close'] * FACTOR\n"
        agent = make_agent(root, source)
        (agent / "tools" / "helper.py").write_text(f"FACTOR = {factor}\n", encoding="utf-8")
        return agent

    bars = random_bars(5)
    first = acceptance.load_strategy(agent_with(tmp_path / "a", 1))
    second = acceptance.load_strategy(agent_with(tmp_path / "b", 3))
    assert (second(bars) / first(bars)).round(6).eq(3.0).all()
    assert "helper" not in sys.modules
    assert str(tmp_path / "a" / "agent" / "tools") not in sys.path


def test_load_strategy_errors(tmp_path):
    with pytest.raises(DataError, match="does not exist"):
        acceptance.load_strategy(tmp_path)
    agent = make_agent(tmp_path, "x = 1\n")
    with pytest.raises(DataError, match="must define positions"):
        acceptance.load_strategy(agent)
    assert callable(acceptance.load_strategy(make_agent(tmp_path / "ok")))


def test_prior_sharpes_and_variance(tmp_path):
    agent = make_agent(tmp_path)
    runs = agent / "runs"
    runs.mkdir()
    for i, value in enumerate((0.01, 0.03)):
        (runs / f"2026-0{i + 1}-eval.json").write_text(json.dumps({"metrics": {"sharpe_period": value}}))
    (runs / "2026-09-eval.json").write_text(json.dumps({"metrics": {"accuracy": 1.0}}))
    (runs / "notes.json").write_text("{}")
    assert acceptance.prior_sharpes(agent) == [0.01, 0.03]
    assert not acceptance.prior_sharpes(tmp_path / "nowhere")
    assert acceptance.trial_variance([0.01, 0.03], 0.02, 1000) == pytest.approx(
        0.001
    )  # spread below the floor
    assert acceptance.trial_variance([0.1, 0.3], 0.2, 1000) == pytest.approx(0.01)  # spread above it
    assert acceptance.trial_variance([0.01], 0.02, 1000) == pytest.approx(0.001)  # too few: 1 / T
    assert acceptance.trial_variance([], 0.02, 0) == 1.0


def test_evaluate_scores_validation_only(tmp_path, bridge_store):
    metrics = acceptance.evaluate(make_agent(tmp_path), store=bridge_store)
    assert all(math.isfinite(v) for v in metrics.values())
    bars = dev.training_bars("4h", bridge_store)
    assert metrics["observations"] == (bars[EVENT_TIME] >= VALIDATION_START).sum()
    assert 0 <= metrics["dsr"] <= metrics["psr"] <= 1
    assert metrics["trades"] > 0
    assert 0 <= metrics["fold_win_share"] <= 1
    assert math.isfinite(metrics["alpha_t"])


def test_alpha_t_is_zero_for_a_tiny_period_and_positive_for_a_real_edge():
    flat = acceptance.Period(pd.Series([0.0, 0.0]), pd.Series([0.0, 0.0]), 0, 0.0, 2190.0)
    assert acceptance.alpha_t(flat) == 0.0
    rng = np.random.default_rng(0)
    market = pd.Series(rng.normal(0, 0.01, 2000))
    edge = acceptance.Period(0.5 * market + 0.0005 + rng.normal(0, 0.002, 2000), market, 5, 1.0, 2190.0)
    assert acceptance.alpha_t(edge) > 5
    constant = acceptance.Period(pd.Series([0.001] * 50), pd.Series([0.001] * 50), 1, 1.0, 2190.0)
    assert acceptance.alpha_t(constant) == 0.0


def test_family_siblings_count_toward_the_trial_total(tmp_path):
    agents = tmp_path / "agents"
    for name, evals in (("root", 3), ("clone", 2)):
        (agents / name).mkdir(parents=True)
        (agents / name / "spec.yaml").write_text("x")
        ledger = Ledger(agents / name)
        ledger.ensure_registered(parent=None if name == "root" else "root")
        for trial in range(evals):
            ledger.append("eval", trial=trial + 1, passed=False, git_sha="abc", evals_sha256="x", primary=0)
    assert acceptance.prior_evaluations(agents / "clone", []) == 5
    assert acceptance.prior_evaluations(agents / "clone", [0.0] * 9) == 9
    assert acceptance.prior_evaluations(tmp_path / "elsewhere" / "a", [0.0, 0.1]) == 2


def test_every_earlier_trial_deflates_more(tmp_path, bridge_store):
    agent = make_agent(tmp_path)
    first = acceptance.evaluate(agent, store=bridge_store)
    runs = agent / "runs"
    runs.mkdir()
    for i in range(40):
        (runs / f"2026-{i:03d}-eval.json").write_text(
            json.dumps({"metrics": {"sharpe_period": 0.001 * (i % 7)}})
        )
    later = acceptance.evaluate(agent, store=bridge_store)
    assert later["dsr"] <= first["dsr"]


def test_evaluate_rejects_peeking(tmp_path, bridge_store):
    with pytest.raises(LookAheadError, match="depend on later bars"):
        acceptance.evaluate(make_agent(tmp_path, PEEKING), store=bridge_store)


def test_dev_data_stops_before_validation(bridge_store):
    bars = dev.dev_bars("4h", bridge_store)
    assert len(bars) > 100
    assert bars["available_at"].max() <= VALIDATION_START
    assert len(dev.training_bars("4h", bridge_store)) > len(bars)
    assert dev.data_dir() == bridge_store.root


def test_dev_intraday_serves_development_bars_for_known_coins_only(bridge_store):
    bars = dev.dev_intraday("BTCUSDT", "1h", bridge_store)
    assert 0 < len(bars) < len(bridge_store.read("binance/spot/klines/BTCUSDT/1h"))
    assert bars["available_at"].max() <= VALIDATION_START
    assert len(dev.dev_intraday(store=bridge_store)) == len(bars)
    for symbol, interval in (("DOGEUSDT", "1h"), ("BTCUSDT", "4h")):
        with pytest.raises(LabError, match="choose a symbol"):
            dev.dev_intraday(symbol, interval, bridge_store)


@pytest.mark.usefixtures("bridge_store")
def test_dev_report_and_default_store():
    def hold_long(bars):
        return pd.Series(1.0, index=bars.index)

    report = dev.dev_report(hold_long)
    assert set(report) == {"sharpe_annual", "max_drawdown", "trades", "fold_win_share", "exposure"}
    assert report["trades"] == 1.0
    assert report["fold_win_share"] == 0.0  # equal to buy and hold apart from costs


def test_data_dir_defaults_to_the_repo(monkeypatch):
    monkeypatch.delenv("LAB_DATA_DIR", raising=False)
    assert dev.data_dir() == REPO / "data"


@pytest.mark.usefixtures("bridge_store")
def test_the_real_agent_package():
    agent = REPO / "agents" / "ict-crypto-bot"
    spec = load_spec(agent)
    module_spec = importlib.util.spec_from_file_location("bot_eval", agent / "evals" / "run.py")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    metrics = module.evaluate(agent)
    assert {c.metric for c in spec.acceptance} <= set(metrics)
    assert spec.primary_metric in metrics
    assert all(math.isfinite(v) for v in metrics.values())


def test_audit_source_refuses_a_data_file_shipped_in_tools(tmp_path):
    agent = make_agent(tmp_path)
    (agent / "tools" / "future.npy").write_bytes(b"x")
    with pytest.raises(LookAheadError, match="data file"):
        acceptance.audit_source(agent)
    (agent / "tools" / "future.npy").unlink()
    (agent / "tools" / "notes.md").write_text("plain text is fine", encoding="utf-8")
    acceptance.audit_source(agent)


def test_a_resizing_below_five_percent_of_capital_is_not_counted_as_a_trade():
    """The trades gate counts material changes only, as the engine does (errata section 4)."""
    bars = random_bars(400)
    positions = pd.Series([0.0] * 100 + [1.0] * 100 + [0.98] * 100 + [1.0] * 100, index=bars.index)
    period = acceptance.period_of(lambda _bars: positions, bars, Costs(0.0, 0.0), bars[EVENT_TIME].iloc[0])
    assert period.trades == 1  # the entry; the 2% wobbles are resizing
