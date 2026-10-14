"""Perpetual-market features and the signal study, on a synthetic store."""

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import random_bars

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.features import derivs, scoring
from lab.research import derivs_report, dev, signal_study, timeframe

HOURS = 14000  # 2022-01-01 to 2023-08: spans the development / validation boundary


@pytest.fixture
def derivs_store(tmp_path, monkeypatch):
    rng = np.random.default_rng(4)
    store = Store(tmp_path / "data")
    spot = random_bars(HOURS, start="2022-01-01T00:00Z", freq="1h")
    store.write("binance/spot/klines/BTCUSDT/1h", spot, [EVENT_TIME])
    perp = spot.copy()
    perp[["open", "high", "low", "close"]] *= 1.0 + 0.002 * rng.standard_normal((HOURS, 1))
    store.write(derivs.PERP_BARS, perp, [EVENT_TIME])
    times = utc(pd.date_range("2022-01-01T00:00Z", periods=HOURS // 8, freq="8h"))
    funding = pd.DataFrame(
        {EVENT_TIME: times, AVAILABLE_AT: times, "funding_rate": rng.normal(1e-4, 5e-5, len(times))}
    )
    store.write(derivs.FUNDING, funding, [EVENT_TIME])
    five = utc(pd.date_range("2022-01-01T00:00Z", periods=HOURS * 12, freq="5min"))
    metrics = pd.DataFrame(
        {
            EVENT_TIME: five,
            AVAILABLE_AT: five + pd.Timedelta(minutes=5),
            "open_interest": 40000 + np.cumsum(rng.normal(0, 30, len(five))),
            "top_trader_position_ratio": 1.2 + 0.1 * rng.standard_normal(len(five)),
            "account_long_short_ratio": 1.3 + 0.1 * rng.standard_normal(len(five)),
            "taker_buy_sell_ratio": 1.0 + 0.1 * rng.standard_normal(len(five)),
        }
    )
    metrics.loc[5000:5100, ["open_interest", "taker_buy_sell_ratio"]] = 0.0  # an outage
    store.write(derivs.METRICS, metrics, [EVENT_TIME])
    monkeypatch.setenv("LAB_DATA_DIR", str(store.root))
    return store


def four_hour(store):
    return timeframe.load_bars(store, "4h")


def test_join_adds_only_what_was_known(derivs_store):
    bars = four_hour(derivs_store)
    joined = derivs.join_derivatives(bars, derivs_store)
    assert set(derivs.RAW_COLUMNS) <= set(joined.columns)
    funding = derivs_store.read(derivs.FUNDING)
    row = 100
    decision = bars.loc[row, AVAILABLE_AT]
    known = funding[funding[AVAILABLE_AT] < decision].iloc[-1]
    assert joined.loc[row, "funding_rate"] == known["funding_rate"]
    perp = timeframe.resample_bars(derivs_store.read(derivs.PERP_BARS), "4h", pd.Timedelta("1h"))
    assert (
        joined.loc[row, "perp_close"]
        == perp.loc[perp[EVENT_TIME] == bars.loc[row, EVENT_TIME], "close"].iloc[0]
    )


def test_join_is_truncation_invariant(derivs_store):
    bars = four_hour(derivs_store)
    full = derivs.join_derivatives(bars, derivs_store)
    for cut in (600, 1500, 2400):
        part = derivs.join_derivatives(bars.iloc[:cut].reset_index(drop=True), derivs_store)
        pd.testing.assert_frame_equal(part, full.iloc[:cut], check_exact=True)


def test_outage_rows_are_skipped(derivs_store):
    bars = four_hour(derivs_store)
    joined = derivs.join_derivatives(bars, derivs_store)
    assert (joined["open_interest"].dropna() > 0).all()
    assert (joined["taker_buy_sell_ratio"].dropna() > 0).all()


def test_features_only_look_backwards(derivs_store):
    bars = four_hour(derivs_store)
    joined = derivs.join_derivatives(bars, derivs_store)
    features = derivs.derivative_features(joined)
    assert list(features.columns) == [
        "funding_z",
        "oi_change",
        "oi_change_z",
        "return_day",
        "long_short_z",
        "top_trader_z",
        "taker_z",
        "basis_z",
    ]
    changed = joined.copy()
    changed.loc[2000:, ["funding_rate", "open_interest", "close", "perp_close"]] *= 3.0
    pd.testing.assert_frame_equal(derivs.derivative_features(changed).iloc[:2000], features.iloc[:2000])
    z = scoring.rolling_z(pd.Series([1.0] * 300))
    assert z.isna().all()  # no variation, so no z-score


def test_signals_and_triggers(derivs_store):
    joined = derivs.join_derivatives(four_hour(derivs_store), derivs_store)
    features = derivs.derivative_features(joined)
    signals = derivs.derivative_signals(features)
    assert list(signals.columns) == [
        "funding_contrarian",
        "oi_trend",
        "oi_flush_reversion",
        "crowd_contrarian",
        "smart_follow",
        "taker_flow",
        "basis_contrarian",
    ]
    missing = features["oi_change"].isna()
    assert signals.loc[missing, "oi_trend"].isna().all()
    assert signals["funding_contrarian"].equals(-features["funding_z"])
    fired = scoring.trigger(pd.Series([2.0, -2.0, 0.5, np.nan, -1.0, 1.0]))
    assert fired.tolist() == [1.0, -1.0, 0.0, 0.0, -1.0, 1.0]


def test_study_and_report(derivs_store, tmp_path, capsys):
    table = signal_study.development_table(derivs_report.FAMILY, derivs_store, cost_bps=20)
    assert len(table) == 21
    assert set(table["horizon"]) == set(signal_study.HORIZONS)
    assert table["q"].between(0, 1).all()
    out = tmp_path / "d.md"
    code = lab(tmp_path, "research", "--data-dir", str(derivs_store.root), "derivs", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "# Perpetual-market signals (development data)" in text
    assert "Leads pre-registered for confirmation" in text


def test_report_lists_survivors(derivs_store, tmp_path, monkeypatch, capsys):
    real = signal_study.development_table

    def planted(*args):
        table = real(*args)
        table.loc[0, ["q", "ic", "stable"]] = [0.01, 0.2, True]
        return table

    monkeypatch.setattr(signal_study, "development_table", planted)
    out = tmp_path / "d.md"
    lab(tmp_path, "research", "--data-dir", str(derivs_store.root), "derivs", "--out", str(out))
    capsys.readouterr()
    assert "Hypotheses that survive correction: funding_contrarian" in out.read_text(encoding="utf-8")


def test_preregistered_leads_are_chosen_by_rule():
    table = pd.DataFrame(
        {
            "signal": ["a", "a", "b", "b", "c", "d"],
            "horizon": [1, 4, 1, 4, 1, 1],
            "ic": [0.02, -0.05, 0.04, 0.01, 0.09, -0.03],
            "stable": [True, True, True, True, False, True],
        }
    )
    leads = signal_study.preregistered_leads(table)
    assert leads["signal"].tolist() == ["a", "b"]
    assert leads["horizon"].tolist() == [4, 1]
    assert signal_study.lead_text(leads.iloc[0]) == "a at 4 bars, expected IC sign -"
    assert signal_study.detectable_ic(400, 4) == pytest.approx(0.25)


def test_one_sided_p():
    assert signal_study.one_sided_p(0.05, 0.04, 1.0) == pytest.approx(0.02)
    assert signal_study.one_sided_p(-0.05, 0.04, 1.0) == pytest.approx(0.98)
    assert signal_study.one_sided_p(-0.05, 0.04, -1.0) == pytest.approx(0.02)


def test_confirmation_uses_validation_only(derivs_store):
    table = signal_study.confirm_leads(derivs_report.FAMILY, derivs_store, cost_bps=20)
    assert len(table) == 2
    assert table["p"].between(0, 1).all()
    inside = dev.training_bars("4h", derivs_store)
    expected_bars = int((inside[signal_study.EVENT_TIME] >= signal_study.VALIDATION_START).sum())
    assert (table["n"] <= expected_bars).all()


def test_confirmation_report_verdicts(derivs_store, tmp_path, monkeypatch, capsys):
    out = tmp_path / "c.md"

    def run():
        code = lab(
            tmp_path, "research", "--data-dir", str(derivs_store.root), "derivs-confirm", "--out", str(out)
        )
        capsys.readouterr()
        return code, out.read_text(encoding="utf-8")

    monkeypatch.setattr(
        signal_study,
        "confirm_leads",
        lambda *_a: pd.DataFrame(
            {
                "signal": ["funding_contrarian"],
                "horizon": [4],
                "dev_ic": [0.05],
                "val_ic": [0.06],
                "n": [4000],
                "p": [0.01],
                "events": [900],
                "net_bps": [12.0],
            }
        ),
    )
    code, text = run()
    assert code == EXIT_OK
    assert "Confirmed on validation: funding_contrarian." in text
    monkeypatch.undo()
    _, text = run()
    assert "# Perpetual-market signals: leads on validation data" in text
