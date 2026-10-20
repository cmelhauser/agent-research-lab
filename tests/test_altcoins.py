"""The XRP and SOL study: breadth flag, legs, decision text, analytics and the report."""

import argparse
from types import SimpleNamespace

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import altcoins, portfolio


def frames(n=1500):
    return {product: prices(n, seed=i) for i, product in enumerate(altcoins.COIN_DATASETS, start=1)}


def funding(n=1500, rate=0.0001):
    start = pd.Timestamp("2018-01-01", tz="UTC")
    times = pd.date_range(start, periods=3 * n, freq="8h")
    return pd.DataFrame(
        {EVENT_TIME: times, AVAILABLE_AT: times + pd.Timedelta(hours=1), "funding_rate": rate}
    )


def test_dated_close_is_ordered_and_indexed_by_utc_start():
    shuffled = prices(30).iloc[::-1]
    close = altcoins.dated_close(shuffled)
    assert close.index.is_monotonic_increasing
    assert str(close.index.tz) == "UTC"
    assert len(close) == 30


def test_breadth_counts_coins_above_their_own_average_and_flags_two():
    rising = prices(300, seed=1, drift=0.01)
    falling = prices(300, seed=2, drift=-0.01)
    four = {"A": rising, "B": rising, "C": falling, "D": falling}
    series, flag = altcoins.breadth_series(four)
    assert set(series["value"]) <= {0.0, 1.0, 2.0, 3.0, 4.0}
    assert (series[AVAILABLE_AT] - series[EVENT_TIME]).eq(pd.Timedelta(days=1)).all()
    assert len(series) == len(flag)
    assert flag.iloc[-1]
    assert series["value"].iloc[-1] == 2.0
    only_one = {"A": rising, "B": falling, "C": falling, "D": falling}
    assert not altcoins.breadth_series(only_one)[1].iloc[-1]


def test_breadth_leg_never_holds_more_than_the_candidate_would():
    four = frames()
    gated = altcoins.breadth_leg(four, altcoins.COSTS)
    plain = portfolio_candidate(four)
    common = gated.held.index.intersection(plain.held.index)
    assert (gated.held.reindex(common) <= plain.held.reindex(common) + 1e-12).all()
    assert gated.held.sum() < plain.held.sum()


def portfolio_candidate(four):
    return altcoins.average(
        altcoins.run_leg(four["BTC-USD"], portfolio.ensemble_rule, altcoins.COSTS),
        altcoins.run_leg(four["ETH-USD"], portfolio.ensemble_rule, altcoins.COSTS),
    )


def test_build_legs_share_dates_from_the_start_and_mix_the_right_coins():
    legs = altcoins.build_legs(frames())
    assert list(legs) == [
        portfolio.CANDIDATE,
        "xrp-trend",
        "sol-trend",
        "xrp-sol-trend",
        "four-coin",
        "breadth",
    ]
    index = legs["sol-trend"].returns.index
    assert index.min() >= altcoins.START
    assert all(leg.returns.index.equals(index) for leg in legs.values())
    pair = (legs["xrp-trend"].returns + legs["sol-trend"].returns) / 2
    pd.testing.assert_series_equal(legs["xrp-sol-trend"].returns, pair, check_names=False)
    assert len(altcoins.build_legs(frames(), altcoins.HIGH_COSTS)["sol-trend"].returns) == len(index)


def judged(name, qualifies, reducer):
    return SimpleNamespace(verdict=SimpleNamespace(name=name, qualifies=qualifies), risk_reducer=reducer)


def test_replacement_text_names_winners_reducers_or_the_negative_result():
    assert "Neither" in altcoins.replacement_text([judged("a", False, False), judged("b", False, False)])
    text = altcoins.replacement_text([judged("a", True, True), judged("b", False, True)])
    assert "`a` meets the replacement rule" in text
    assert "`b` meets the risk-reducer rule" in text
    assert "`a` meets the risk-reducer rule" not in text


def test_replacement_section_tabulates_both_agents():
    legs = altcoins.build_legs(frames())
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    text = "\n".join(altcoins.replacement_section(returns))
    for word in ("four-coin", "breadth", "risk reducer"):
        assert word in text


def test_cost_rows_never_improve_with_higher_costs():
    for row in altcoins.cost_rows(frames()):
        assert row[3] <= row[1] + 1e-12
        assert row[4] <= row[2] + 1e-12


def test_coin_returns_share_dates_and_start_at_the_study_start():
    returns = altcoins.coin_returns(frames())
    assert list(returns.columns) == list(altcoins.COIN_DATASETS)
    assert returns.index.min() >= altcoins.START
    assert not returns.isna().any().any()


def test_yearly_funding_is_three_payments_a_day_for_a_year():
    assert np.isclose(altcoins.yearly_funding(funding(rate=0.0001)), 3 * 0.0001 * 365)


def test_analytics_reports_risk_correlation_and_funding():
    text = "\n".join(altcoins.analytics(frames(), {p: funding() for p in altcoins.COIN_DATASETS}))
    for heading in ("beta to BTC", "### Correlation of daily returns", "by calendar year"):
        assert heading in text


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    for i, dataset in enumerate(altcoins.COIN_DATASETS.values(), start=1):
        store.write(dataset, prices(1500, seed=i), [EVENT_TIME])
    for dataset in altcoins.FUNDING_DATASETS.values():
        store.write(dataset, funding(), [EVENT_TIME])
    out = tmp_path / "a.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "altcoins", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in (
        "# Altcoin study",
        "DSR at 69 trials",
        "## Replacement agents against the candidate",
        "## Descriptive analytics",
    ):
        assert heading in text
    assert altcoins.altcoins_report(store, argparse.Namespace()).startswith("# Altcoin study")
