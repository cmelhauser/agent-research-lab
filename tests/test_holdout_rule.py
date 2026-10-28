"""Holdout rule v2 in code: write-ahead record, family-level refusal, bootstrap share and label."""

import json

import numpy as np
import pytest

from lab.errors import LabError
from lab.research import holdout_rule as rule


def rows(root):
    return [json.loads(x) for x in (root / rule.RECORDS).read_text(encoding="utf-8").splitlines()]


def test_a_claim_needs_confirmation_and_writes_the_started_row_first(tmp_path):
    with pytest.raises(LabError, match="confirm-one-shot"):
        rule.claim(tmp_path, "s", "f", "c", False)
    assert not (tmp_path / rule.RECORDS).exists()  # a refusal records nothing
    stamp = rule.claim(tmp_path, "s", "f", "c", True)
    assert rows(tmp_path) == [
        {"study": "s", "family": "f", "candidate": "c", "ran_at": stamp, "state": "started"}
    ]


def test_a_crash_after_the_claim_still_blocks_a_second_read(tmp_path):
    rule.claim(tmp_path, "s", "f", "c", True)  # the study crashed here: no finished row
    with pytest.raises(LabError, match="already run"):
        rule.claim(tmp_path, "s", "other-family", "other", True)


@pytest.mark.parametrize(
    ("study", "family", "candidate"),
    [("s2", "f", "c2"), ("s2", "f2", "c"), ("f", "x", "y")],
    ids=["same-family", "same-candidate", "study-names-a-family"],
)
def test_a_family_or_candidate_already_read_is_refused(tmp_path, study, family, candidate):
    rule.claim(tmp_path, "s", "f", "c", True)
    with pytest.raises(LabError, match="already run"):
        rule.claim(tmp_path, study, family, candidate, True)


def test_older_rows_without_a_family_still_block_by_candidate(tmp_path):
    rule.append(tmp_path, {"candidate": "btc+eth-ensemble", "confirmed": True})
    with pytest.raises(LabError, match="already run"):
        rule.claim(tmp_path, "new-study", "btc+eth-ensemble", "x", True)
    assert len(rule.read_records(tmp_path)) == 1
    assert rule.claim(tmp_path, "other", "unrelated", "u", True)


def test_finish_appends_the_outcome_to_the_claim(tmp_path):
    rule.claim(tmp_path, "s", "f", "c", True)
    rule.finish(tmp_path, {"study": "s", "family": "f"}, {"label": "rejected"})
    assert rows(tmp_path)[-1] == {"study": "s", "family": "f", "label": "rejected", "state": "finished"}


def test_the_bootstrap_share_is_reproducible_and_separates_signal_from_noise():
    rng = np.random.default_rng(0)
    up = rng.normal(0.01, 0.01, 300)
    assert rule.positive_share(up, 1) == rule.positive_share(up, 1) > 0.99
    assert rule.positive_share(-up, 1) < 0.01
    assert 0.2 < rule.positive_share(rng.normal(0.0, 0.01, 300), 1) < 0.8


def test_the_label_needs_a_positive_cagr_and_the_bootstrap_share_to_be_confirmed():
    assert rule.label(1.0, 0.1, True, 0.9) == rule.CONFIRMED
    assert rule.label(1.0, -0.06, True, 0.9) == rule.NOT_REJECTED  # the old sma100 case
    assert rule.label(1.0, 0.1, True, 0.5) == rule.NOT_REJECTED
    assert rule.label(1.0, 0.1, False, 0.9) == rule.REJECTED
    assert rule.label(-0.1, 0.1, True, 0.9) == rule.REJECTED
    assert rule.label(1.0, 0.1, True, 0.9, own_conditions=False) == rule.REJECTED
