"""The one-shot holdout of dollar-weak and nfci-easing: verdict logic, text and the run-once command."""

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices
from test_ensemble import macro_frame

from lab.backtest.engine import Costs
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, ensemble_holdout, ensemble_two, portfolio

EXIT_OK, EXIT_NOT_CONFIRMED, EXIT_ERROR = 0, 1, 2


def daily(n=900, seed=0, mean=0.001, vol=0.02):
    index = pd.date_range("2024-01-01", periods=n, freq="D", tz="UTC")
    return pd.Series(np.random.default_rng(seed).normal(mean, vol, n), index=index)


def test_an_agent_is_confirmed_only_when_all_three_conditions_hold():
    bench = daily(seed=1, mean=0.0, vol=0.04)
    good = ensemble_holdout.judge_agent("good", daily(seed=2, mean=0.004, vol=0.01), bench)
    assert good.confirmed
    assert good.positive_sharpe
    assert good.drawdown_not_worse
    assert good.pooled_significant
    losing = ensemble_holdout.judge_agent("losing", daily(seed=3, mean=-0.004, vol=0.01), bench)
    assert not losing.positive_sharpe
    assert not losing.confirmed
    risky = ensemble_holdout.judge_agent(
        "risky", daily(seed=4, mean=0.004, vol=0.06), daily(seed=1, mean=0.0, vol=0.01)
    )
    assert not risky.drawdown_not_worse
    assert not risky.confirmed
    weak = ensemble_holdout.judge_agent("weak", daily(seed=5, mean=0.0002, vol=0.02), bench)
    assert not weak.pooled_significant


def test_the_holdout_judges_only_the_holdout_but_the_pooled_test_uses_all_history():
    bench = daily(seed=1, mean=0.0, vol=0.04)
    agent = daily(seed=2, mean=0.002, vol=0.01)
    early = ensemble_holdout.judge_agent("a", agent, bench, start=pd.Timestamp("2024-03-01", tz="UTC"))
    late = ensemble_holdout.judge_agent("a", agent, bench, start=pd.Timestamp("2025-01-01", tz="UTC"))
    assert late.days < early.days
    assert late.alpha_t_pooled == pytest.approx(early.alpha_t_pooled)


def synthetic_world(n=1900):
    btc, eth = prices(n, seed=1, drift=0.0008), prices(n, seed=2, drift=0.0008)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.date_range("2019-01-01", periods=n, freq="D", tz="UTC")
        frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
    series = {
        dataset: macro_frame(n + 400, seed=i)
        for i, (dataset, _) in enumerate(ensemble_two.FILTERS.values(), start=5)
    }
    return btc, eth, series


def test_holdout_test_runs_both_agents_and_reports_context():
    btc, eth, series = synthetic_world()
    result = ensemble_holdout.holdout_test(btc, eth, series, start=pd.Timestamp("2023-06-01", tz="UTC"))
    assert [a.name for a in result.agents] == list(ensemble_holdout.AGENTS)
    assert set(result.context) == {
        portfolio.CANDIDATE,
        "ensemble (candidate and both agents)",
        "50/50 buy and hold",
    }
    assert result.both_confirmed == all(a.confirmed for a in result.agents)


def test_the_text_names_the_decision_both_ways():
    btc, eth, series = synthetic_world()
    result = ensemble_holdout.holdout_test(btc, eth, series, start=pd.Timestamp("2023-06-01", tz="UTC"))
    both = result._replace(
        agents=[
            a._replace(positive_sharpe=True, drawdown_not_worse=True, pooled_significant=True)
            for a in result.agents
        ]
    )
    assert "third shadow paper account" in ensemble_holdout.holdout_text(both, 10.0)
    one = both._replace(agents=[both.agents[0], both.agents[1]._replace(positive_sharpe=False)])
    text = ensemble_holdout.holdout_text(one, 10.0)
    assert "Not both agents are confirmed" in text
    assert "10 bps per side" in text


def test_the_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth, series = synthetic_world(2300)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    for dataset, frame in series.items():
        store.write(dataset, frame, [EVENT_TIME])
    assert lab(tmp_path, "research", "ensemble-holdout") == EXIT_ERROR  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "ensemble-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, EXIT_NOT_CONFIRMED}
    capsys.readouterr()
    assert (tmp_path / ensemble_holdout.RESULTS).exists()
    records = (tmp_path / ensemble_holdout.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 2
    assert all(ensemble_holdout.STUDY in line for line in records)
    assert lab(tmp_path, "research", "ensemble-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
    assert len((tmp_path / ensemble_holdout.RECORDS).read_text(encoding="utf-8").splitlines()) == 2
    assert Costs(5.0, 5.0).per_side == pytest.approx(0.001)
