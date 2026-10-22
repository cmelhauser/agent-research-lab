"""The firm allocator: the firm table, the nearest family cell, the owner's limits and the report."""

import argparse
import math

import numpy as np
import pytest
from conftest import lab
from test_diversifiers import write_store
from test_prop import with_hourly_and_funding

from lab.cli import EXIT_OK
from lab.errors import LabError
from lab.research import allocator, prop

YAML = """
- name: Alpha
  plan: 2-step
  sizes: [25000, 50000, 100000]
  fees: {25000: 250, 50000: 450, 100000: 800}
  phases: [0.10, 0.05]
  daily_cap: 0.05
  floor: 0.10
  floor_model: static
  time_limit_days: null
  min_trading_days: 5
  qualifying_day: 0.008
  consistency_cap: null
  bots: allowed
  funding_charged: true
  split: 0.8
  verified: true
- name: Beta
  plan: 1-step
  sizes: [50000]
  fees: {50000: 500}
  phases: [0.10]
  daily_cap: 0.04
  floor: 0.08
  floor_model: eod_trailing
  time_limit_days: 30
  min_trading_days: null
  qualifying_day: null
  consistency_cap: 0.4
  bots: forbidden
  funding_charged: unknown
  split: 0.9
  verified: false
- name: Gamma
  plan: 2-step
  sizes: [25000]
  fees: {}
  floor_model: unknown
  time_limit_days: unknown
  bots: unknown
"""


def write_firms(tmp_path):
    path = tmp_path / "docs" / "research" / "prop-firms.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(YAML, encoding="utf-8")
    return path


def test_the_firm_table_loads_with_unknowns_as_none(tmp_path):
    firms = allocator.load_firms(write_firms(tmp_path))
    assert [f.name for f in firms] == ["Alpha", "Beta", "Gamma"]
    assert firms[0].fees == {25000: 250.0, 50000: 450.0, 100000: 800.0}
    assert firms[1].time_limit_days == 30
    assert firms[2].time_limit_days is None  # "unknown" is treated as no known limit
    assert firms[2].fees == {}
    assert firms[2].phases == (0.10, 0.05)
    with pytest.raises(LabError, match="missing"):
        allocator.load_firms(tmp_path / "nope.yaml")


def test_firms_map_to_the_nearest_family_cell_and_fit_is_strict(tmp_path):
    firms = allocator.load_firms(write_firms(tmp_path))
    alpha, beta, gamma = firms[0], firms[1], firms[2]
    cell = allocator.to_cell(alpha)
    assert cell == prop.RuleSet((0.10, 0.05), 0.05, 0.10, False, (5, 0.008), None, None, None)
    assert allocator.fits(alpha)
    cell = allocator.to_cell(beta)
    assert cell.phases == (0.10,)
    assert cell.cap == 0.04  # the firm's own numbers, not the nearest family cell
    assert cell.floor == 0.08
    assert cell.trailing
    assert cell.time_limit == 30
    assert cell.consistency == 0.40
    assert allocator.to_cell(gamma).cap == 0.05  # the family default where the matrix has no number
    charged = prop.Paths(np.zeros(730), np.zeros((730, 24)), np.zeros((730, 24)), np.full(730, 0.0002))
    assert allocator.firm_paths(alpha, charged).funding == pytest.approx(
        0.0002
    )  # Binance funding, already in
    assert allocator.firm_paths(alpha._replace(funding_charged=False), charged).funding == pytest.approx(0.0)
    swap = allocator.firm_paths(alpha._replace(name="Velotrade"), charged).funding
    assert swap == pytest.approx(0.0002 * allocator.SWAP_YEARLY["Velotrade"] / allocator.FUNDING_DRAG_YEARLY)
    assert (swap > 0.0002).all()  # an 18% swap costs more than Binance's rate
    assert not allocator.fits(beta)
    assert not allocator.fits(gamma)  # an unknown floor model never fits


def test_value_and_the_cap(monkeypatch):
    assert allocator.value_of(50_000, None, 0.9, 0.12, 0.8) is None
    assert allocator.value_of(50_000, 500.0, math.nan, 0.12, 0.8) is None
    value = allocator.value_of(50_000, 500.0, 1.0, 0.12, 0.8)
    assert value == pytest.approx(0.12 * 50_000 * 0.8 - 500)
    assert allocator.value_of(50_000, 500.0, 1.0, -0.3, 0.8) == pytest.approx(
        -500.0
    )  # never worse than the fee
    monkeypatch.setattr(allocator, "PILOT_SIZES", (250_000,))
    firm = allocator.Firm(
        "X", {}, (0.1,), None, None, "static", None, None, None, None, "allowed", True, 0.8, True
    )
    rng = np.random.default_rng(1)
    paths = prop.Paths.from_daily(rng.normal(0.001, 0.01, 1500))
    with pytest.raises(LabError, match="cap"):
        allocator.attempts(firm, paths)


def test_attempts_price_funding_in_and_ranking_needs_fit_verified_and_bots(tmp_path):
    firms = allocator.load_firms(write_firms(tmp_path))
    rng = np.random.default_rng(2)
    paths = prop.Paths.from_daily(rng.normal(0.002, 0.01, 2000))
    rows = [row for firm in firms for row in allocator.attempts(firm, paths)]
    assert len(rows) == 6
    alpha_rows = [r for r in rows if r.firm == "Alpha"]
    assert all(r.fits and r.verified for r in alpha_rows)
    best = allocator.ranked(rows)
    assert {r.firm for r in best} == {"Alpha"}  # Beta is forbidden and does not fit; Gamma is unknown
    assert all(not math.isnan(r.p_pass_stop) for r in alpha_rows)
    text = allocator.allocator_text(rows, firms)
    assert "Best eligible attempt" in text or "No eligible firm has a positive value" in text
    assert "## Eligible firms" in text
    assert allocator.allocator_text([], firms).count("No firm is eligible yet") == 1


def test_attempts_without_a_decided_score_give_nan_rows(tmp_path):
    firms = allocator.load_firms(write_firms(tmp_path))
    paths = prop.Paths.from_daily(np.zeros(50))  # too short for any full-window start
    rows = allocator.attempts(firms[0], paths)
    assert all(math.isnan(r.p_pass) for r in rows)
    assert all(r.value is None for r in rows)


def test_report_end_to_end(tmp_path, capsys, monkeypatch):
    store = write_store(tmp_path)
    write_firms(tmp_path)
    rng = np.random.default_rng(3)
    monkeypatch.setattr(
        allocator, "strategy_paths_for", lambda _store: prop.Paths.from_daily(rng.normal(0.002, 0.01, 1500))
    )
    out = tmp_path / "a.md"
    monkeypatch.chdir(tmp_path)
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "allocator", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "# Firm allocator" in text
    assert "Alpha" in text
    assert allocator.allocator_report(store, argparse.Namespace()).startswith("# Firm allocator")


def test_strategy_paths_for_uses_the_real_data_path(tmp_path):
    store = with_hourly_and_funding(write_store(tmp_path))
    paths = allocator.strategy_paths_for(store)
    assert paths.daily.shape[0] == paths.lows.shape[0]
    assert paths.per_side == pytest.approx(0.003)


def test_lever_values_change_one_assumption_at_a_time():
    base = allocator.Attempt("x", 50_000, True, True, "allowed", 400.0, 0.2, 0.4, 90.0, 0.8, 0.05, 0.0, 0.2)
    unknown = allocator.lever_values(base._replace(fee=None))
    assert unknown == [None, None, None]
    no_refund = allocator.lever_values(base._replace(p_pass_decided=0.5))
    assert no_refund[0] == pytest.approx(0.5 * 0.05 * 50_000 * 0.8 - 400)  # income already includes breaches
    assert no_refund[1] is None  # the refund lever needs the firm to say so
    refunded = allocator.lever_values(base._replace(value=-100.0, refund=True, p_pass_decided=0.5))
    assert refunded[1] == pytest.approx(-100.0 + 400 * 0.2 * 0.8)
    assert refunded[2] == pytest.approx(
        0.2 * 0.05 * 50_000 * 0.8 * 4 - 400
    )  # five expected years, capped at 4
    sure = allocator.lever_values(base._replace(p_survive=1.0))
    assert sure[2] == pytest.approx(0.2 * 0.05 * 50_000 * 0.8 * allocator.LIFE_YEARS - 400)


def test_the_firm_table_carries_the_refund_flag():
    firms = {f.name: f for f in allocator.load_firms(allocator.FIRMS_FILE)}
    assert firms["HyroTrader"].fee_refund is True
    assert firms["Velotrade"].fee_refund is None


def test_the_headline_recommends_only_a_positive_value():
    row = allocator.Attempt("X", 50_000, True, True, "allowed", 400.0, 0.2, 0.4, 90.0, 0.8, 0.05, 120.0, 0.2)
    assert allocator.best_line(row).startswith("**Best eligible attempt:** X at 50,000 USD")
    assert "point estimate" in allocator.best_line(row)
    loss = allocator.best_line(row._replace(value=-60.0))
    assert loss.startswith("**No eligible firm has a positive value per attempt.**")
    assert "-60" in loss
