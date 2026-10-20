"""P8: the press layers, the pre-registered rule and the report."""

import argparse
import math

import pytest
from conftest import lab
from test_diversifiers import write_store
from test_prop import with_hourly_and_funding

from lab.cli import EXIT_OK
from lab.research import p8, prop


def summary(weak_pass, weak_survive):
    return prop.Summary("x", 0.75, weak_pass, 0.3, 50.0, weak_survive, 0.1, 0.0, 4)


def test_the_press_takes_the_picked_size_back_to_one():
    assert pytest.approx(1.0) == 0.75 * (1 + p8.PRESS)
    assert [layers.press_after for layers in p8.ITEMS.values()] == [0.02, 0.04]
    assert all(layers.sizer and layers.guard for layers in p8.ITEMS.values())


def test_the_rule_needs_a_higher_pass_rate_and_kept_survival():
    base = summary(0.2, 0.5)
    assert p8.judge("a", summary(0.24, 0.5), base).adopted
    assert not p8.judge("a", summary(0.21, 0.5), base).adopted  # not enough more passes
    assert not p8.judge("a", summary(0.3, 0.4), base).adopted  # survival falls too far
    assert not p8.judge("a", summary(0.3, math.nan), base).adopted
    assert p8.judge("a", summary(0.3, 0.1), summary(0.2, math.nan)).adopted


def test_report_end_to_end(tmp_path, capsys, monkeypatch):
    store = with_hourly_and_funding(write_store(tmp_path))
    few = prop.decision_family()[:2]
    monkeypatch.setattr(p8, "decision_family", lambda: few)
    out = tmp_path / "p8.md"
    assert lab(tmp_path, "research", "--data-dir", str(store.root), "p8", "--out", str(out)) == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "## The pre-registered rule" in text
    assert "press-2" in text
    assert p8.p8_report(store, argparse.Namespace()).startswith("# P8")
