"""The one-shot holdout of sol-trend: verdict, text and the run-once command (never the real data)."""

import pandas as pd
from conftest import lab
from test_classical import prices

from lab.data.store import EVENT_TIME, Store
from lab.research import altcoins, altcoins_holdout

EXIT_OK, EXIT_NOT_PASSED, EXIT_ERROR = 0, 1, 2
START = pd.Timestamp("2023-06-01", tz="UTC")


def frames(n=2200):
    return {p: prices(n, seed=i, drift=0.0008) for i, p in enumerate(altcoins.COIN_DATASETS, start=1)}


def test_holdout_test_judges_the_agent_and_reports_context():
    result = altcoins_holdout.holdout_test(frames(), start=START)
    assert result.agent.name == altcoins_holdout.AGENT
    assert result.agent.days > 0
    assert set(result.context) == {
        "btc+eth-ensemble",
        "sol-trend",
        altcoins_holdout.ENSEMBLE,
        "sol-trend at 30 bps per side",
        "SOL buy and hold",
        "50/50 BTC and ETH buy and hold",
    }
    if not result.agent.confirmed:
        assert not result.ensemble_passes


def test_the_text_covers_each_outcome():
    result = altcoins_holdout.holdout_test(frames(), start=START)
    good = result.agent._replace(positive_sharpe=True, drawdown_not_worse=True, pooled_significant=True)
    bad = good._replace(positive_sharpe=False)
    assert "ensemble check passes" in altcoins_holdout.holdout_text(
        result._replace(agent=good, ensemble_passes=True)
    )
    assert "ensemble check fails" in altcoins_holdout.holdout_text(
        result._replace(agent=good, ensemble_passes=False)
    )
    assert "is not confirmed" in altcoins_holdout.holdout_text(
        result._replace(agent=bad, ensemble_passes=False)
    )


def test_the_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    for product, dataset in altcoins.COIN_DATASETS.items():
        store.write(dataset, frames(3000)[product], [EVENT_TIME])
    assert lab(tmp_path, "research", "altcoins-holdout") == EXIT_ERROR  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "altcoins-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, EXIT_NOT_PASSED}
    capsys.readouterr()
    assert (tmp_path / altcoins_holdout.RESULTS).exists()
    records = (tmp_path / altcoins_holdout.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 1
    assert altcoins_holdout.STUDY in records[0]
    assert lab(tmp_path, "research", "altcoins-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
