"""The no-trade band: the band rule, turnover, the decision and the one-shot holdout."""

import argparse

import pandas as pd
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import band, classical, portfolio

EXIT_ERROR = 2


def test_the_band_keeps_small_changes_and_acts_on_large_ones_and_on_zero():
    target = pd.Series([0.0, 0.50, 0.52, 0.56, 0.0, 0.3, 0.33, 0.0])
    held = band.banded(target)
    assert held.tolist() == [0.0, 0.5, 0.5, 0.56, 0.0, 0.3, 0.33, 0.0]
    wobble = pd.Series([0.0, 0.5, 0.52, 0.5, 0.52, 0.5, 0.52])
    assert band.banded(wobble).tolist() == [0.0, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5]
    assert band.turnover_per_year(band.banded(wobble)) < band.turnover_per_year(wobble)


def world(tmp_path, n=2300):
    store = Store(tmp_path / "data")
    frames = {}
    for i, (coin, dataset) in enumerate(band.COINS, start=1):
        frame = prices(n, seed=i, drift=0.0006)
        frame[EVENT_TIME] = pd.date_range("2019-01-01", periods=n, freq="D", tz="UTC")
        frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(days=1)
        store.write(dataset, frame, [EVENT_TIME])
        frames[coin] = frame
    return store, frames


def test_legs_share_dates_and_the_band_lowers_turnover(tmp_path):
    _store, frames = world(tmp_path, 1200)
    built = band.legs(frames, Costs(5.0, 5.0))
    assert set(built) == {portfolio.CANDIDATE, band.BANDED}
    assert built[band.BANDED].returns.index.equals(built[portfolio.CANDIDATE].returns.index)
    assert built[band.BANDED].returns.index.min() >= band.START
    assert band.turnover_per_year(built[band.BANDED].held) < band.turnover_per_year(
        built[portfolio.CANDIDATE].held
    )
    case = band.run_case(frames, "10 bps", Costs(5.0, 5.0))
    assert set(case.sharpe) == set(built)
    assert len(case.rows) == 2


def test_the_verdict_needs_all_three_conditions():
    at_10 = band.Case(
        "10",
        {portfolio.CANDIDATE: 1.0, band.BANDED: 0.97},
        {portfolio.CANDIDATE: 10.0, band.BANDED: 4.0},
        [],
        [],
    )
    at_60 = band.Case(
        "60",
        {portfolio.CANDIDATE: 0.8, band.BANDED: 0.85},
        {portfolio.CANDIDATE: 10.0, band.BANDED: 4.0},
        [],
        [],
    )
    assert band.judge(at_10, at_60).supported
    assert "is supported" in band.decision_text(band.judge(at_10, at_60))
    weak = at_10._replace(sharpe={portfolio.CANDIDATE: 1.0, band.BANDED: 0.9})
    verdict = band.judge(weak, at_60)
    assert not verdict.sharpe_at_10
    assert "not supported" in band.decision_text(verdict)
    busy = at_10._replace(turnover={portfolio.CANDIDATE: 10.0, band.BANDED: 6.0})
    assert not band.judge(busy, at_60).turnover_halved


def test_report_end_to_end(tmp_path, capsys):
    store, _frames = world(tmp_path)
    out = tmp_path / "b.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "band", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## 10 bps per side" in text
    assert "## 60 bps per side" in text
    assert "turnover per year" in text
    assert band.band_report(store, argparse.Namespace()).startswith("# No-trade band")


def test_the_holdout_runs_once(tmp_path, capsys):
    store, _frames = world(tmp_path, 2600)
    assert lab(tmp_path, "research", "band-holdout") == EXIT_ERROR
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "band-holdout", "--confirm-one-shot")
    assert code in {EXIT_OK, 1}
    capsys.readouterr()
    text = (tmp_path / band.RESULTS).read_text(encoding="utf-8")
    assert "Confirmed" in text or "Not confirmed" in text
    assert lab(tmp_path, "research", "band-holdout", "--confirm-one-shot") == EXIT_ERROR
    assert "already run" in capsys.readouterr().err
    result = band.holdout_test(store, pd.Timestamp("2024-06-01", tz="UTC"))
    assert result.days > 0
    assert "Confirmed" in band.holdout_text(result._replace(confirmed=True))
    assert band.COINS[0][1] == classical.DAILY
