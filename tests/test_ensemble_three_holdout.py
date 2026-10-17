"""The one-shot holdout of the third-batch joiners: verdict, text and the run-once command."""

import pandas as pd
from conftest import lab
from test_classical import prices
from test_ensemble import macro_frame, supply_frame

from lab.data.store import EVENT_TIME, Store
from lab.research import classical, ensemble_three, ensemble_three_holdout, portfolio

EXIT_OK, EXIT_NOT_PASSED, EXIT_ERROR = 0, 1, 2
START = pd.Timestamp("2023-06-01", tz="UTC")


def world(n=2400):
    btc, eth = prices(n, seed=1, drift=0.0008), prices(n, seed=2, drift=0.0008)
    inputs = {
        dataset: macro_frame(n + 400, seed=i)
        for i, dataset in enumerate(
            (*ensemble_three_holdout.INPUTS[:4], ensemble_three_holdout.DOLLAR), start=10
        )
    }
    inputs[ensemble_three.USDC] = supply_frame(n + 400, seed=20)
    inputs[ensemble_three.TOTAL] = supply_frame(n + 400, seed=21)
    return btc, eth, inputs


def test_holdout_test_judges_each_joiner_and_reports_context():
    btc, eth, inputs = world()
    result = ensemble_three_holdout.holdout_test(btc, eth, inputs, start=START)
    assert [a.name for a in result.agents] == list(ensemble_three_holdout.JOINERS)
    assert set(result.context) == {
        portfolio.CANDIDATE,
        "ensemble (candidate and confirmed agents)",
        "ensemble (candidate and all four)",
        "dollar-weak",
        "50/50 buy and hold",
    }
    confirmed = [a for a in result.agents if a.confirmed]
    if len(confirmed) < ensemble_three_holdout.MIN_CONFIRMED:
        assert not result.ensemble_passes


def test_the_text_covers_each_outcome():
    btc, eth, inputs = world()
    result = ensemble_three_holdout.holdout_test(btc, eth, inputs, start=START)
    good = [
        a._replace(positive_sharpe=True, drawdown_not_worse=True, pooled_significant=True)
        for a in result.agents
    ]
    bad = [a._replace(positive_sharpe=False) for a in result.agents]
    passes = ensemble_three_holdout.holdout_text(result._replace(agents=good, ensemble_passes=True), 10.0)
    assert "ensemble check passes" in passes
    assert "nothing is changed automatically" in passes
    assert "ensemble check fails" in ensemble_three_holdout.holdout_text(
        result._replace(agents=good, ensemble_passes=False), 10.0
    )
    few = ensemble_three_holdout.holdout_text(result._replace(agents=bad, ensemble_passes=False), 10.0)
    assert "Fewer than 2 agents are confirmed" in few
    assert "10 bps per side" in few


def test_the_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth, inputs = world(2400)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    for dataset, frame in inputs.items():
        store.write(dataset, frame, [EVENT_TIME])
    assert lab(tmp_path, "research", "ensemble-three-holdout") == EXIT_ERROR  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "ensemble-three-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, EXIT_NOT_PASSED}
    capsys.readouterr()
    assert (tmp_path / ensemble_three_holdout.RESULTS).exists()
    records = (tmp_path / ensemble_three_holdout.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 4
    assert all(ensemble_three_holdout.STUDY in line for line in records)
    assert lab(tmp_path, "research", "ensemble-three-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
