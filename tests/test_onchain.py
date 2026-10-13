"""On-chain features and the on-chain signal family, on a synthetic store."""

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from fakes import random_bars

from lab.cli import EXIT_OK
from lab.data.market import ONCHAIN_METRICS
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.features import onchain
from lab.research import onchain_report, signal_study, timeframe

HOURS = 14000


@pytest.fixture
def onchain_store(tmp_path, monkeypatch):
    rng = np.random.default_rng(8)
    store = Store(tmp_path / "data")
    store.write("binance/spot/klines/BTCUSDT/1h", random_bars(HOURS, start="2022-01-01T00:00Z"), [EVENT_TIME])
    days = utc(pd.date_range("2021-12-01T00:00Z", periods=HOURS // 24 + 120, freq="D"))
    frame = pd.DataFrame({EVENT_TIME: days, AVAILABLE_AT: days + pd.Timedelta(days=2)})
    for column in ONCHAIN_METRICS.values():
        frame[column] = 1000 * np.exp(np.cumsum(rng.normal(0, 0.02, len(days))))
    store.write(onchain.ONCHAIN, frame, [EVENT_TIME])
    monkeypatch.setenv("LAB_DATA_DIR", str(store.root))
    return store


def test_join_uses_only_days_that_had_become_available(onchain_store):
    bars = timeframe.load_bars(onchain_store, "4h")
    joined = onchain.join_onchain(bars, onchain_store)
    data = onchain_store.read(onchain.ONCHAIN)
    row = 300
    known = data[data[AVAILABLE_AT] < bars.loc[row, AVAILABLE_AT]].iloc[-1]
    assert joined.loc[row, "mvrv"] == known["mvrv"]
    assert set(onchain.COLUMNS) <= set(joined.columns)


def test_join_is_truncation_invariant(onchain_store):
    bars = timeframe.load_bars(onchain_store, "4h")
    full = onchain.join_onchain(bars, onchain_store)
    for cut in (500, 1200):
        part = onchain.join_onchain(bars.iloc[:cut].reset_index(drop=True), onchain_store)
        pd.testing.assert_frame_equal(part, full.iloc[:cut], check_exact=True)


def test_features_look_backwards_and_signals_are_oriented(onchain_store):
    bars = timeframe.load_bars(onchain_store, "4h")
    joined = onchain.join_onchain(bars, onchain_store)
    features = onchain.onchain_features(joined)
    assert list(features.columns) == [
        "mvrv_z",
        "netflow_z",
        "supply_change_z",
        "active_change_z",
        "hash_change_z",
        "fee_z",
    ]
    changed = joined.copy()
    changed.loc[1500:, list(onchain.COLUMNS)] *= 5.0
    pd.testing.assert_frame_equal(onchain.onchain_features(changed).iloc[:1500], features.iloc[:1500])
    signals = onchain.onchain_signals(features)
    assert signals["mvrv_contrarian"].equals(-features["mvrv_z"])
    assert signals["network_growth"].equals(features["active_change_z"])
    assert len(signals.columns) == 6


def test_family_reports(onchain_store, tmp_path, capsys):
    table = signal_study.development_table(onchain_report.FAMILY, onchain_store, cost_bps=20)
    assert len(table) == 18
    out = tmp_path / "o.md"
    for command, heading in (
        ("onchain", "# On-chain signals (development data)"),
        ("onchain-confirm", "# On-chain signals: leads on validation data"),
    ):
        code = lab(tmp_path, "research", "--data-dir", str(onchain_store.root), command, "--out", str(out))
        assert code == EXIT_OK
        capsys.readouterr()
        assert heading in out.read_text(encoding="utf-8")
