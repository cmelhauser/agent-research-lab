"""On-chain filters on the trend rule: variants, lagged daily features, flags, the report."""

import numpy as np
import pandas as pd
import pytest
from test_ict_revisit import hourly

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.features.onchain import ONCHAIN
from lab.research import onchain_filters as of
from lab.research.ict_revisit import SOURCE, SYMBOLS

DAYS = 1100


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = Store(tmp_path_factory.mktemp("onchain") / "data")
    root.write(SOURCE.format(SYMBOLS["BTC"]), hourly(days=DAYS, seed=1, start="2020-01-01"), [EVENT_TIME])
    rng = np.random.default_rng(4)
    stamp = utc(pd.date_range("2019-01-01", periods=DAYS + 400, freq="D", tz="UTC"))
    n = len(stamp)
    mvrv = 2 + np.cumsum(rng.normal(0, 0.02, n))
    mvrv[900] += 3.0  # one extreme reading
    frame = pd.DataFrame(
        {
            EVENT_TIME: stamp,
            AVAILABLE_AT: stamp + pd.Timedelta(days=2),
            "active_addresses": 1000 + rng.normal(0, 50, n),
            "mvrv": mvrv,
            "fees_btc": 10 + rng.normal(0, 1, n),
            "exchange_inflow": 500 + rng.normal(0, 30, n),
            "exchange_outflow": 480 + rng.normal(0, 30, n),
            "hash_rate": 1e8 + np.cumsum(rng.normal(0, 1e5, n)),
            "exchange_supply": 2e6 + np.cumsum(rng.normal(0, 100, n)),
            "transactions": 300000.0,
        }
    )
    root.write(ONCHAIN, frame, [EVENT_TIME])
    return root


def test_there_are_thirteen_variants_with_the_pre_registered_coverage():
    found = of.variants()
    assert len(found) == 13
    assert len({v.name for v in found}) == 13
    assert {v.coin for v in found} == {"BTC"}
    assert [v.horizon for v in found if v.feature == "mvrv_pct"] == ["daily"]
    assert {v.side for v in found if v.feature in ("active", "hash")} == {-1}


def test_features_are_indexed_by_the_day_they_became_available(store):
    raw = of.raw_daily(store)
    assert raw.index.is_monotonic_increasing
    assert raw.index[0] == pd.Timestamp("2019-01-03", tz="UTC")  # two days after the first event day
    assert set(raw.columns) == {"mvrv", "mvrv_pct", "netflow", "supply", "active", "hash", "fees"}
    assert raw["supply"].iloc[: of.CHANGE_DAYS].isna().all()


def test_flags_use_the_previous_days_value_and_the_stated_side(store):
    raw = of.raw_daily(store)
    spike = raw["mvrv"].diff().idxmax()
    hot = of.Variant("h", "mvrv", 1, "daily", "BTC")
    flagged = of.flag(raw, hot)
    assert not flagged.loc[spike]  # lagged a day
    assert flagged.loc[spike + pd.Timedelta(days=1)]
    assert not of.flag(raw, hot._replace(side=-1)).loc[spike + pd.Timedelta(days=1)]
    weekly = of.flag(raw, hot._replace(horizon="weekly"))
    assert weekly.sum() >= 1
    top = of.flag(raw, of.Variant("p", "mvrv_pct", 1, "daily", "BTC"))
    assert top.sum() > 0
    assert not top.iloc[: of.PCT_MIN].any()  # not before a year of history


def test_the_report_runs_end_to_end(store, monkeypatch):
    monkeypatch.setattr(of, "START", pd.Timestamp("2021-06-01", tz="UTC"))
    text = of.onchain_filters_report(store, None)
    assert "trials 145 to 157" in text
    assert "effective trial count" in text
    assert "BTC MVRV top decile (daily)" in text
    assert "BTC fee spike (weekly)" in text
