"""The ICT revisit: the 30 pre-registered variants, their positions, the trial arithmetic and the report."""

import numpy as np
import pandas as pd
import pytest
from test_classical import prices

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc
from lab.research import ict_revisit as ir
from lab.research.classical import DAILY
from lab.research.portfolio import ETH_DAILY


def hourly(days=500, seed=1, start="2023-01-01"):
    rng = np.random.default_rng(seed)
    n = days * 24
    close = 100 * np.exp(np.cumsum(rng.normal(0.00005, 0.01, n)))
    opens = np.concatenate(([100.0], close[:-1]))
    stamp = utc(pd.date_range(start, periods=n, freq="h", tz="UTC"))
    return pd.DataFrame(
        {
            EVENT_TIME: stamp,
            AVAILABLE_AT: stamp + pd.Timedelta(hours=1),
            "open": opens,
            "high": np.maximum(opens, close) * 1.002,
            "low": np.minimum(opens, close) * 0.998,
            "close": close,
            "volume": 1.0,
        }
    )


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    root = Store(tmp_path_factory.mktemp("ict") / "data")
    for i, symbol in enumerate(ir.SYMBOLS.values()):
        root.write(ir.SOURCE.format(symbol), hourly(seed=i + 1), [EVENT_TIME])
    root.write(DAILY, prices(900, seed=7), [EVENT_TIME])
    root.write(ETH_DAILY, prices(900, seed=8), [EVENT_TIME])
    return root


def test_there_are_thirty_distinct_variants_in_four_groups():
    found = ir.variants()
    assert len(found) == ir.TRIAL_COUNT == 30
    assert len({v.name for v in found}) == 30
    counts = {g: sum(1 for v in found if v.group == g) for g in "ABCD"}
    assert counts == {"A": 16, "B": 4, "C": 8, "D": 2}
    assert {v.coin for v in found} == {"BTC", "ETH"}


def test_bars_are_resampled_sorted_and_cut_before_the_holdout(store):
    four, day = ir.coin_bars(store, "BTC", "4h"), ir.coin_bars(store, "BTC", "1d")
    assert four[EVENT_TIME].diff().dropna().eq(pd.Timedelta("4h")).all()
    assert day[EVENT_TIME].diff().dropna().eq(pd.Timedelta("1D")).all()
    assert day.index.equals(pd.RangeIndex(len(day)))
    assert ir.coin_bars(store, "ETH", "1h").shape[0] == 500 * 24


def test_every_variants_position_is_long_or_flat_on_the_bars_index(store):
    for v in ir.variants():
        bars = ir.coin_bars(store, v.coin, v.timeframe)
        got = ir.position(bars, v)
        assert got.index.equals(bars.index)
        assert got.min() >= 0.0
        assert got.max() <= 1.0


def test_trend_and_its_reversal_are_never_long_together_and_the_filters_only_remove_exposure(store):
    bars = ir.coin_bars(store, "BTC", "1d")
    base = ir.Variant("x", "A", "BTC", "1d", "trend")
    up = ir.position(bars, base)
    down = ir.position(bars, base._replace(kind="reversal-trend"))
    assert (up * down).sum() == 0
    plain = ir.ensemble_rule(bars["close"])
    for kind in ("filter-up", "filter-not-down"):
        filtered = ir.position(bars, base._replace(kind=kind))
        assert (filtered <= plain + 1e-12).all()
    assert (ir.position(bars, base._replace(kind="filter-up")) <= up * plain + 1e-12).all()


def test_the_killzone_variant_is_flat_outside_the_sessions(store):
    bars = ir.coin_bars(store, "BTC", "1h")
    got = ir.position(bars, ir.Variant("k", "D", "BTC", "1h", "killzone"))
    zones = ir.ict.killzones(bars)[list(ir.ict.KILLZONES)].any(axis=1)
    assert (got[~zones] == 0).all()
    assert got.sum() > 0


def test_the_trial_arithmetic_and_the_deflated_sharpe_fall_with_more_trials():
    assert ir.effective_count(30, 0.0) == 30
    assert ir.effective_count(30, 1.0) == 1.0
    assert ir.effective_count(30, 0.4) == pytest.approx(0.4 + 0.6 * 30)
    rng = np.random.default_rng(0)
    daily = pd.Series(rng.normal(0.002, 0.01, 800))
    assert ir.deflated(daily, 1.0, 0.001) > ir.deflated(daily, 30.0, 0.001)


def test_mean_correlation_uses_the_common_days_and_skips_short_overlaps():
    rng = np.random.default_rng(2)
    base = pd.Series(rng.normal(0, 1, 200), index=pd.date_range("2020-01-01", periods=200, tz="UTC"))
    twin = base * 2.0
    short = base.iloc[:10]
    assert ir.mean_correlation([base, twin]) == pytest.approx(1.0)
    assert ir.mean_correlation([base, twin, short]) == pytest.approx(1.0)


def test_a_variant_joins_only_when_every_part_of_the_bar_holds():
    index = pd.date_range("2020-01-01", periods=400, tz="UTC")
    rng = np.random.default_rng(5)
    held = pd.Series(rng.normal(0.0005, 0.03, 400), index=index)
    mine = pd.Series(rng.normal(0.002, 0.004, 400), index=index)
    candidate = pd.Series(rng.normal(0, 0.01, 400), index=index)
    variant = ir.Variant("v", "A", "BTC", "1d", "trend")
    out = ir.Outcome(variant, mine, 0.0, 10, 0.5)
    assert ir.joins(out, held, candidate, dsr=0.9, base=None)
    assert not ir.joins(out, held, candidate, dsr=0.7, base=None)  # the Deflated Sharpe falls short
    assert not ir.joins(out, held, mine * 1.0, dsr=0.9, base=None)  # too correlated with the candidate
    assert not ir.joins(out, held, candidate, dsr=0.9, base=100.0)  # group B: not above the unfiltered rule
    assert ir.joins(out, held, candidate, dsr=0.9, base=0.0)
    weak = ir.Outcome(variant, mine * 0.0 + rng.normal(0, 0.03, 400), 0.0, 10, 0.5)
    assert not ir.joins(
        weak, held * 0.0001, candidate, dsr=0.9, base=None
    )  # drawdown above half of buy and hold's


def test_the_report_runs_end_to_end_on_stored_bars(store):
    text = ir.ict_revisit_report(store, None)
    assert "trials 96 to 125" in text
    assert "effective trial count" in text
    assert text.count("| A BTC 4h trend |") == 1
    assert "D ETH 1h killzone" in text
    assert "Deflated Sharpe, floor variance (descriptive)" in text
