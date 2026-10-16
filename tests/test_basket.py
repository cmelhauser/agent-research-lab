"""The basket study: equal mixing of legs, common dates, the decision text and the report."""

import argparse

import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import basket, portfolio
from lab.research.improve import Leg


def leg(values, held, start="2020-01-01"):
    index = pd.date_range(start, periods=len(values), freq="D", tz="UTC")
    return Leg(pd.Series(values, index=index), pd.Series(held, index=index))


def test_equal_mix_weights_every_leg_the_same_on_common_dates():
    a, b, c = (
        leg([0.03, 0.03, 0.03], [1, 1, 1]),
        leg([0.0, 0.0, 0.0], [0, 0, 0]),
        leg([0.0, 0.0], [1, 0], "2020-01-02"),
    )
    mixed = basket.equal_mix([a, b, c])
    assert len(mixed.returns) == 2  # only the dates all three share
    assert mixed.returns.iloc[0] == pytest.approx(0.01)  # one third of 3%
    assert mixed.held.iloc[0] == pytest.approx(2 / 3)
    single = basket.equal_mix([a])
    pd.testing.assert_series_equal(single.returns, a.returns)


def frames(n=700):
    return {product: prices(n, seed=i) for i, product in enumerate(basket.COINS, start=1)}


def test_basket_returns_share_dates_and_include_each_coin():
    returns = basket.basket_returns(frames())
    assert list(returns.columns[:2]) == [portfolio.CANDIDATE, basket.BASKET]
    assert set(returns.columns[2:]) == set(basket.COINS)
    assert len(returns) == len(returns.dropna())
    shorter = frames()
    shorter["BCH-USD"] = shorter["BCH-USD"].iloc[300:].reset_index(drop=True)
    assert len(basket.basket_returns(shorter)) < len(returns)


def test_decision_text_names_a_qualifier_or_the_negative_result():
    assert "does not qualify" in basket.decision_text([])
    text = basket.decision_text([basket.BASKET])
    assert "qualifies" in text
    assert "third shadow paper account" in text


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    for product, dataset in basket.COINS.items():
        store.write(dataset, frames()[product], [EVENT_TIME])
    out = tmp_path / "b.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "basket", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("## Headline numbers", "## Against the shadow candidate", "## Sharpe by calendar year"):
        assert heading in text
    assert basket.basket_report(store, argparse.Namespace()).startswith("# Basket study")
