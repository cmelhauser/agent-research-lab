"""The one-shot holdout of the diversifier sleeves: verdict logic, text and the run-once command."""

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices
from test_diversifiers import etf
from test_ensemble import macro_frame

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, diversifiers, diversifiers_holdout, ensemble_two, portfolio

EXIT_OK, EXIT_NOT_CONFIRMED, EXIT_ERROR = 0, 1, 2
TICKERS = ["BIL", "GLD", "IEF", "SPY", "PDBC", "DBMF"]


def daily(n=400, seed=0, mean=0.001, vol=0.02):
    index = pd.date_range("2025-01-01", periods=n, freq="D", tz="UTC")
    return pd.Series(np.random.default_rng(seed).normal(mean, vol, n), index=index)


def test_a_sleeve_is_confirmed_only_with_a_positive_sharpe_and_a_low_correlation():
    bucket, bench = daily(seed=1, vol=0.03), daily(seed=2, vol=0.03)
    good = diversifiers_holdout.judge_sleeve("good", daily(seed=3, mean=0.002, vol=0.005), bucket, bench)
    assert good.confirmed
    assert good.days == 400
    losing = diversifiers_holdout.judge_sleeve("losing", daily(seed=4, mean=-0.003, vol=0.005), bucket, bench)
    assert not losing.positive_sharpe
    assert not losing.confirmed
    tracking = diversifiers_holdout.judge_sleeve("tracking", bucket * 0.5 + 0.001, bucket, bench)
    assert tracking.positive_sharpe
    assert not tracking.uncorrelated
    assert not tracking.confirmed


def synthetic_world(n=2400):
    btc, eth = prices(n, seed=1, drift=0.0008), prices(n, seed=2, drift=0.0008)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.date_range("2018-06-01", periods=n, freq="D", tz="UTC")
        frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
    series = {
        dataset: macro_frame(n + 400, seed=i)
        for i, (dataset, _) in enumerate(ensemble_two.FILTERS.values(), start=5)
    }
    closes = {t: etf(1700, seed=i, start="2018-06-01") for i, t in enumerate(TICKERS)}
    return btc, eth, series, closes


def as_frames(closes):
    return {
        t: pd.DataFrame(
            {
                EVENT_TIME: c.index,
                AVAILABLE_AT: c.index + pd.Timedelta(days=1),
                "adjclose": c.values,
                "close": c.values,
                "dividend": 0.0,
            }
        )
        for t, c in closes.items()
    }


def test_holdout_test_judges_every_sleeve_and_runs_the_ensemble_check():
    btc, eth, series, closes = synthetic_world()
    result = diversifiers_holdout.holdout_test(
        btc, eth, series, closes, start=pd.Timestamp("2023-06-01", tz="UTC")
    )
    assert [s.name for s in result.sleeves] == list(diversifiers.SLEEVES)
    confirmed = [s for s in result.sleeves if s.confirmed]
    assert (result.ensemble is None) == (not confirmed)
    if result.ensemble is None:
        assert not result.ensemble_passes


def test_the_text_covers_no_sleeve_failed_check_and_recommendation():
    btc, eth, series, closes = synthetic_world()
    result = diversifiers_holdout.holdout_test(
        btc, eth, series, closes, start=pd.Timestamp("2023-06-01", tz="UTC")
    )
    none = result._replace(sleeves=[s._replace(positive_sharpe=False) for s in result.sleeves], ensemble=None)
    assert "No sleeve is confirmed" in diversifiers_holdout.holdout_text(none, 10.0)
    some = result._replace(
        sleeves=[s._replace(positive_sharpe=True, uncorrelated=True) for s in result.sleeves],
        ensemble=(0.5, 0.1, 0.1),
        ensemble_passes=False,
    )
    assert "ensemble check fails" in diversifiers_holdout.holdout_text(some, 10.0)
    text = diversifiers_holdout.holdout_text(some._replace(ensemble_passes=True), 10.0)
    assert "none is added automatically" in text
    assert "10 bps per side" in text


def test_the_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth, series, closes = synthetic_world(2400)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    for dataset, frame in series.items():
        store.write(dataset, frame, [EVENT_TIME])
    for ticker, frame in as_frames(closes).items():
        frame["symbol"] = ticker
        store.write(diversifiers.DATASET.format(ticker), frame, ["symbol", EVENT_TIME])
    assert lab(tmp_path, "research", "diversifiers-holdout") == EXIT_ERROR  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "diversifiers-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, EXIT_NOT_CONFIRMED}
    capsys.readouterr()
    assert (tmp_path / diversifiers_holdout.RESULTS).exists()
    records = (tmp_path / diversifiers_holdout.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 3
    assert all(diversifiers_holdout.STUDY in line for line in records)
    assert lab(tmp_path, "research", "diversifiers-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
    assert len((tmp_path / diversifiers_holdout.RECORDS).read_text(encoding="utf-8").splitlines()) == 3
