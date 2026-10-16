"""The portfolio study: rules, alignment, the pre-registered decision and the report."""

import argparse

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import classical, portfolio


def returns_frame(candidate_shift: float, n=3000) -> pd.DataFrame:
    rng = np.random.default_rng(0)
    base = rng.normal(0.0015, 0.02, n)
    index = pd.date_range("2018-01-01", periods=n, freq="D", tz="UTC")
    crash = base + candidate_shift
    crash[700:720] = -0.1  # a drawdown the incumbent does not have
    return pd.DataFrame(
        {
            portfolio.INCUMBENT: base,
            "btc-ensemble": base + candidate_shift,
            "btc+eth": crash,
            "btc+eth-ensemble": base + candidate_shift,
        },
        index=index,
    )


def test_rules_are_between_flat_and_fully_invested_and_the_incumbent_matches_classical():
    close = prices()["close"]
    single, ensemble = portfolio.single_rule(close), portfolio.ensemble_rule(close)
    pd.testing.assert_series_equal(single, classical.rules(close)[classical.CANDIDATE])
    assert ensemble.between(0.0, 1.0).all()
    assert not ensemble.equals(single)


def test_candidates_share_dates_and_the_portfolio_is_the_average_of_its_legs():
    btc, eth = prices(900, seed=1), prices(700, seed=2).iloc[200:].reset_index(drop=True)
    out = portfolio.candidate_returns(btc, eth, Costs(5.0, 5.0))
    assert list(out.columns) == [portfolio.INCUMBENT, *portfolio.CANDIDATES]
    assert out.index.min() >= pd.Timestamp(eth[EVENT_TIME].min())
    assert len(out) == len(out.dropna())
    legs = portfolio.leg_returns(btc, portfolio.single_rule, Costs(5.0, 5.0)).reindex(out.index)
    pd.testing.assert_series_equal(out[portfolio.INCUMBENT], legs, check_names=False)
    held = portfolio.held_returns(btc, out.index)
    assert len(held) == len(out)
    assert held.notna().all()


def test_a_clearly_better_candidate_qualifies_and_one_with_a_deeper_drawdown_does_not():
    verdicts = {v.name: v for v in portfolio.judge(returns_frame(0.0008))}
    assert verdicts["btc-ensemble"].qualifies
    assert not verdicts["btc+eth"].qualifies
    assert not verdicts["btc+eth"].drawdown_ok  # a better Sharpe does not excuse a deeper drawdown
    winner = portfolio.chosen(list(verdicts.values()))
    assert winner is not None
    assert winner.p_better == max(v.p_better for v in verdicts.values() if v.qualifies)
    assert "qualifies" in portfolio.decision_text(list(verdicts.values()))


def test_no_candidate_qualifies_when_none_beats_the_incumbent():
    verdicts = portfolio.judge(returns_frame(-0.0008))
    assert portfolio.chosen(verdicts) is None
    assert "incumbent stays" in portfolio.decision_text(verdicts)


def test_summary_and_yearly_tables_cover_every_strategy():
    frame = returns_frame(0.001, 800)
    rows = portfolio.summary_rows(frame, {"B&H": frame[portfolio.INCUMBENT]})
    assert [r[0] for r in rows] == [*frame.columns, "B&H"]
    years = portfolio.yearly_rows(frame)
    assert years[0][0] == 2018
    assert all(len(r) == 1 + len(frame.columns) for r in years)


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    store.write(classical.DAILY, prices(900, seed=1), [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, prices(900, seed=2), [EVENT_TIME])
    out = tmp_path / "p.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "portfolio", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("## Headline numbers", "## Against the incumbent", "## Sharpe by calendar year"):
        assert heading in text
    assert portfolio.portfolio_report(store, argparse.Namespace()).startswith("# Portfolio study")
