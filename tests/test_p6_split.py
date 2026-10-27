"""P6 per-coin caps at cap divided by the number of coins: the legs' sizing and the report."""

import argparse

import numpy as np
import pytest
from test_p6 import world

from lab.research import p6, p6_split, prop


def test_each_leg_is_sized_to_its_share_of_the_cap(tmp_path):
    _store, inputs, _base = world(tmp_path)
    split = p6_split.split_paths(inputs, 0.05)
    legs = p6.legs_for(inputs, p6.CRYPTO)
    assert split.daily.shape == (len(inputs.index),)
    shared = p6.combine([p6.cap_aware(leg, 0.05 / len(legs)) for leg in legs])
    assert np.array_equal(split.daily, shared.daily)
    for leg in legs:  # a smaller cap can only shrink each leg's positions
        assert (np.abs(p6.cap_aware(leg, 0.025).daily) <= np.abs(p6.cap_aware(leg, 0.05).daily) + 1e-12).all()


def test_the_scale_is_the_cap_over_the_number_of_coins_on_a_hand_made_path():
    daily = np.concatenate([np.zeros(70), [-0.10], np.full(5, 0.01)])
    paths = prop.Paths.from_daily(daily)
    sized = p6.cap_aware(paths, 0.05 / len(p6_split.COINS))
    assert sized.daily[71] == pytest.approx(0.01 * p6.K * 0.025 / 0.10)


@pytest.mark.parametrize("adopted", [False, True], ids=["not-adopted", "adopted"])
def test_report_end_to_end(tmp_path, monkeypatch, adopted):
    store, _inputs, _base = world(tmp_path)
    few = prop.decision_family()[:2]
    monkeypatch.setattr(p6_split, "decision_family", lambda: few)
    monkeypatch.setattr(p6, "decision_family", lambda: few)
    if adopted:
        monkeypatch.setattr(p6_split, "judge", lambda item, *_args: p6.Verdict(item, "baseline", True, True))
    text = p6_split.p6_split_report(store, argparse.Namespace())
    assert text.startswith("# P6 item 2 again")
    assert ("is adopted" in text) is adopted
    assert "cap not divided" in text
