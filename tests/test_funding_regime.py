"""Funding-rate regime filters: the variants, each regime's flag and its one-day lag, and the report."""

import numpy as np
import pandas as pd
from test_derivs_filters import store  # noqa: F401  # pylint: disable=unused-import

from lab.research import funding_regime as fr


def test_there_are_eight_variants_in_trial_order():
    found = fr.variants()
    assert len(found) == 8
    assert [v.coin for v in found[:4]] == ["BTC"] * 4
    assert [v.feature for v in found[4:]] == list(fr.REGIMES)
    assert all(v.side == 1 and v.horizon == "daily" for v in found)


def regime(name):
    return fr.Variant(name, name, 1, "daily", "BTC")


def test_each_regime_flags_the_state_it_names_one_day_late():
    index = pd.date_range("2020-01-01", periods=600, freq="D", tz="UTC")
    funding = pd.Series(0.0003, index=index)
    funding.iloc[200:260] = -0.0002  # two months of shorts paying
    funding.iloc[400:440] = 0.003  # six weeks of rich funding
    raw = pd.DataFrame({"funding": funding})
    negative = fr.flag(raw, regime("negative regime"))
    assert not negative.iloc[:218].any()  # the 30-day mean turns negative after 18 days of the stretch
    assert negative.iloc[220]
    assert negative.iloc[260]  # still flagged the day after the stretch ends (the one-day lag)
    assert not negative.iloc[300]
    froth = fr.flag(raw, regime("froth regime"))
    assert froth.iloc[432]
    assert not froth.iloc[380]
    assert not froth.iloc[: fr.YEAR_MIN].any()  # nothing before 180 days of the 30-day mean
    cooling = fr.flag(raw, regime("cooling"))
    assert cooling.iloc[210]  # F30 drops under F90 during the negative stretch
    assert not cooling.iloc[300]
    confirm = fr.flag(raw, regime("no confirmation"))
    assert confirm.iloc[206]  # F7 <= 0 after five negative days, lagged
    assert not confirm.iloc[200]
    for flagged in (negative, froth, cooling, confirm):
        assert flagged.dtype == bool
        assert not flagged.iloc[0]


def test_a_flag_never_uses_the_day_it_decides():
    index = pd.date_range("2020-01-01", periods=400, freq="D", tz="UTC")
    rng = np.random.default_rng(1)
    raw = pd.DataFrame({"funding": rng.normal(0.0001, 0.0003, 400)}, index=index)
    changed = raw.copy()
    changed.iloc[-1] = -1.0
    for name in fr.REGIMES:
        assert fr.flag(raw, regime(name)).iloc[-1] == fr.flag(changed, regime(name)).iloc[-1]


def test_the_report_runs_end_to_end(store, monkeypatch):  # noqa: F811
    monkeypatch.setattr(fr, "START", pd.Timestamp("2021-06-01", tz="UTC"))
    text = fr.funding_regime_report(store, None)
    assert text.startswith("# Funding-rate regimes on the trend rule")
    assert "trials 176 to 183" in text
    assert "ETH no confirmation" in text
    assert "effective trial count" in text
