"""Perpetual-market filters on the trend rule: variants, daily features, lagged flags, the bar, the report."""

import numpy as np
import pandas as pd
import pytest
from test_ict_revisit import hourly

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.research import derivs_filters as df
from lab.research.ict_revisit import SOURCE

DAYS = 1100


def funding_frame(seed):
    rng = np.random.default_rng(seed)
    stamp = utc(pd.date_range("2020-01-01", periods=DAYS * 3, freq="8h", tz="UTC"))
    rate = rng.normal(0.0001, 0.00005, len(stamp))
    rate[800] = 0.01  # one extreme print
    return pd.DataFrame({EVENT_TIME: stamp, AVAILABLE_AT: stamp, "funding_rate": rate})


def metrics_frame():
    rng = np.random.default_rng(9)
    stamp = utc(pd.date_range("2020-01-01", periods=DAYS * 24, freq="h", tz="UTC"))
    n = len(stamp)
    return pd.DataFrame(
        {
            EVENT_TIME: stamp,
            AVAILABLE_AT: stamp + pd.Timedelta(minutes=5),
            "open_interest": 1000 + np.cumsum(rng.normal(0, 5, n)).clip(-900),
            "top_trader_position_ratio": 1.0,
            "account_long_short_ratio": 1.5 + rng.normal(0, 0.1, n),
            "taker_buy_sell_ratio": 1.0 + rng.normal(0, 0.05, n),
        }
    )


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = Store(tmp_path_factory.mktemp("derivs") / "data")
    for i, symbol in enumerate(df.SYMBOLS.values()):
        spot = hourly(days=DAYS, seed=i + 1, start="2020-01-01")
        root.write(SOURCE.format(symbol), spot, [EVENT_TIME])
        perp = spot.assign(close=spot["close"] * 1.001)
        root.write(df.PERP.format(symbol), perp, [EVENT_TIME])
        root.write(df.FUNDING.format(symbol), funding_frame(i), [EVENT_TIME])
    root.write(df.METRICS, metrics_frame(), [EVENT_TIME])
    return root


def test_there_are_eighteen_variants_with_the_pre_registered_coverage():
    found = df.variants()
    assert len(found) == 18
    assert len({v.name for v in found}) == 18
    assert sum(1 for v in found if v.coin == "ETH") == 6  # funding hot, cold and basis hot, daily and weekly
    assert {v.feature for v in found if v.coin == "BTC"} == {"funding", "basis", "oi", "longs", "taker"}
    assert {v.side for v in found if v.feature == "taker"} == {-1}


def test_the_daily_frame_has_funding_summed_by_day_a_basis_and_btc_only_metrics(store):
    btc, eth = df.raw_daily(store, "BTC"), df.raw_daily(store, "ETH")
    assert {"funding", "basis", "oi", "longs", "taker"} <= set(btc.columns)
    assert set(eth.columns) == {"funding", "basis"}
    assert btc["funding"].max() > 0.009  # the day with the extreme print
    assert btc["basis"].dropna().iloc[5] == pytest.approx(0.001, rel=0.05)
    assert btc.index.is_monotonic_increasing


def test_the_weekly_version_is_a_seven_day_mean_and_open_interest_uses_changes(store):
    raw = df.raw_daily(store, "BTC")
    daily = df.Variant("d", "funding", 1, "daily", "BTC")
    weekly = daily._replace(horizon="weekly")
    assert df.feature(raw, daily).equals(raw["funding"])
    assert df.feature(raw, weekly).iloc[20] == pytest.approx(raw["funding"].iloc[14:21].mean())
    oi = df.Variant("o", "oi", 1, "daily", "BTC")
    assert df.feature(raw, oi).iloc[20] == pytest.approx(raw["oi"].iloc[20] / raw["oi"].iloc[19] - 1.0)
    assert df.feature(raw, oi._replace(horizon="weekly")).iloc[20] == pytest.approx(
        raw["oi"].iloc[20] / raw["oi"].iloc[13] - 1.0
    )


def test_a_flag_uses_only_the_previous_days_value_and_the_stated_side(store):
    raw = df.raw_daily(store, "BTC")
    hot = df.Variant("h", "funding", 1, "daily", "BTC")
    cold = hot._replace(side=-1)
    spike = raw["funding"].idxmax()
    flagged = df.flag(raw, hot)
    assert not flagged.loc[spike]  # the spike day itself is not flagged: the feature is lagged a day
    assert flagged.loc[spike + pd.Timedelta(days=1)]
    assert not df.flag(raw, cold).loc[spike + pd.Timedelta(days=1)]


def test_the_filtered_rule_is_flat_on_flagged_days_and_the_base_is_unchanged(store):
    raw = df.raw_daily(store, "BTC")
    bars = df.coin_bars(store, "BTC", "1d")
    hot = df.Variant("h", "funding", 1, "daily", "BTC")
    out, base = df.run_variant(hot, raw, bars)
    assert out.daily.index.min() >= df.START
    assert len(out.flagged) >= 1
    assert out.flagged.index.isin(base.index).all()
    assert not out.daily.equals(base)


def test_a_filter_joins_only_when_every_part_of_the_bar_holds():
    index = pd.date_range("2021-01-01", periods=500, tz="UTC")
    rng = np.random.default_rng(3)
    base = pd.Series(rng.normal(0.001, 0.02, 500), index=index)
    better = base + 0.001  # a steady improvement
    flagged = base.iloc[:10]
    out = df.Outcome(df.Variant("v", "funding", 1, "daily", "BTC"), better, better, flagged)
    row = df.row_of(out, base, n_eff=4.0, variance=0.001)
    assert row.sharpe > row.base_sharpe
    assert row.flagged_share == pytest.approx(10 / 500)
    assert row.joins == (row.p_better >= 0.8 and row.dsr >= 0.75 and row.drawdown <= row.base_drawdown)
    too_many = df.Outcome(out.variant, better, better, base.iloc[:300])
    assert not df.row_of(too_many, base, 4.0, 0.001).joins  # flagged on 60% of days
    same = df.Outcome(out.variant, base, base, flagged)
    assert not df.row_of(same, base, 4.0, 0.001).joins  # no gain
    none = df.Outcome(out.variant, better, better, base.iloc[:0])
    assert df.row_of(none, base, 4.0, 0.001).removed_mean == 0.0


def test_the_report_runs_end_to_end(store):
    text = df.derivs_filters_report(store, None)
    assert "trials 127 to 144" in text
    assert "effective trial count" in text
    assert "BTC longs crowded (daily)" in text
    assert "ETH basis hot (weekly)" in text
