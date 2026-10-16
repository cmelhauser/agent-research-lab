"""The portfolio study: rules, alignment, the pre-registered decision and the report."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import lab
from test_classical import prices

from lab.backtest.engine import Costs
from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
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


def long_frame(seed: int) -> pd.DataFrame:
    days = pd.date_range("2018-01-01", "2026-03-01", freq="D", tz="UTC")
    frame = prices(len(days), seed=seed, drift=0.0008)
    frame[EVENT_TIME] = days
    frame[AVAILABLE_AT] = days + pd.Timedelta(days=1)
    return frame


def long_frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    return long_frame(11), long_frame(12)


def make_holdout(**overrides):
    base = {
        "days": 500,
        "sharpe": 1.0,
        "sharpe_bench": 1.2,
        "max_dd": 0.2,
        "max_dd_bench": 0.4,
        "cagr": 0.3,
        "cagr_bench": 0.5,
        "alpha_t_holdout": 0.5,
        "alpha_t_pooled": 2.5,
        "positive_sharpe": True,
        "drawdown_not_worse": True,
        "pooled_significant": True,
        "sharpe_incumbent": 0.9,
        "max_dd_incumbent": 0.25,
    }
    return portfolio.PortfolioHoldout(**{**base, **overrides})


def test_confirmation_needs_all_three_conditions():
    assert make_holdout().confirmed
    assert not make_holdout(positive_sharpe=False).confirmed
    assert not make_holdout(drawdown_not_worse=False).confirmed
    assert not make_holdout(pooled_significant=False).confirmed


def test_holdout_test_judges_only_the_holdout_but_uses_all_history():
    btc, eth = long_frames()
    result = portfolio.holdout_test(btc, eth, Costs())
    assert result.days == int((btc[EVENT_TIME] >= portfolio.HOLDOUT_START).sum())
    assert result.positive_sharpe == (result.sharpe > 0)
    assert result.drawdown_not_worse == (result.max_dd <= result.max_dd_bench)
    assert result.pooled_significant == (result.alpha_t_pooled >= portfolio.POOLED_ALPHA_T)
    later = portfolio.holdout_test(btc, eth, Costs(), start=pd.Timestamp("2026-01-01", tz="UTC"))
    assert later.days < result.days
    assert later.alpha_t_pooled == pytest.approx(result.alpha_t_pooled)


def test_the_benchmark_is_an_equal_weight_buy_and_hold():
    btc, eth = long_frames()
    index = portfolio.candidate_returns(btc, eth).index
    bench = portfolio.benchmark_returns(btc, eth, index)
    expected = (portfolio.held_returns(btc, index) + portfolio.held_returns(eth, index)) / 2
    pd.testing.assert_series_equal(bench, expected)


def test_holdout_text_names_the_verdict_the_incumbent_and_the_caveat():
    confirmed = portfolio.holdout_text(make_holdout(), 10.0)
    assert "**Confirmed**" in confirmed
    assert "incumbent sma100+voltarget" in confirmed
    failed = portfolio.holdout_text(make_holdout(positive_sharpe=False), 10.0)
    assert "**Not confirmed**" in failed
    assert "holdout Sharpe is positive: no" in failed
    assert "cannot say whether the candidate beats the incumbent" in failed


def test_the_holdout_command_runs_once(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth = long_frames()
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    assert lab(tmp_path, "research", "portfolio-holdout") == 2  # refuses without the flag
    assert "--confirm-one-shot" in capsys.readouterr().err
    code = lab(tmp_path, "research", "portfolio-holdout", "--confirm-one-shot")
    assert code in {0, 1}
    capsys.readouterr()
    assert (tmp_path / portfolio.RESULTS).exists()
    records = (tmp_path / portfolio.RECORDS).read_text(encoding="utf-8").splitlines()
    assert len(records) == 1
    assert portfolio.CANDIDATE in records[0]
    assert lab(tmp_path, "research", "portfolio-holdout", "--confirm-one-shot") == 2
    assert "already run" in capsys.readouterr().err
    assert len((tmp_path / portfolio.RECORDS).read_text(encoding="utf-8").splitlines()) == 1


def test_the_preregistrations_are_committed_and_name_the_candidate():
    docs = Path(__file__).resolve().parents[1] / "docs/research"
    text = (docs / "preregistration-portfolio-holdout.md").read_text()
    assert portfolio.CANDIDATE in text
    assert "alpha t-statistic" in text
    assert "btc-ensemble" in (docs / "preregistration-portfolio.md").read_text()
