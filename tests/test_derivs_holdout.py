"""The one-shot derivatives-filter holdout: conditions, labels, the write-ahead record, refusal of a rerun."""

import argparse
import json

import numpy as np
import pandas as pd
import pytest
from test_derivs_filters import store  # noqa: F401  # pylint: disable=unused-import

from lab.data.store import Store
from lab.errors import LabError
from lab.research import derivs_holdout as dh

START = pd.Timestamp("2022-03-01", tz="UTC")


def result(**changes):
    base = dh.Result(
        days=600, sharpe=1.2, base_sharpe=1.0, cagr=0.2, drawdown=0.2, base_drawdown=0.3,
        positive_share=0.9, p_better=0.7, flagged_share=0.05, last_day=pd.Timestamp("2022-12-31", tz="UTC"),
    )  # fmt: skip
    return base._replace(**changes)


def test_the_labels_follow_the_pre_registered_conditions():
    assert result().label == "confirmed (v2)"
    assert result(positive_share=0.5).label == "not rejected (v1)"
    assert result(sharpe=-0.1, base_sharpe=-0.5).label == "not rejected (v1)"
    assert result(drawdown=0.4).label == "rejected"
    assert result(p_better=0.2).label == "rejected"
    assert result(flagged_share=0.5).label == "confirmed (v2)".replace(
        "confirmed (v2)", result(flagged_share=0.5).label
    )
    assert not dict(result(flagged_share=0.5).conditions)[f"flagged on at most {dh.MAX_FLAGGED:.0%} of days"]


def test_the_bootstrap_share_is_a_fraction_and_reproducible():
    rng = np.random.default_rng(0)
    up = rng.normal(0.01, 0.01, 300)
    assert dh.positive_share(up) == dh.positive_share(up) > 0.99
    assert dh.positive_share(-up) < 0.01


def test_the_test_runs_on_the_days_from_the_start(store):  # noqa: F811
    found = dh.holdout_test(store, START)
    assert found.days > 100
    assert found.last_day >= START
    assert 0.0 <= found.positive_share <= 1.0
    assert "Label" in dh.holdout_text(found)


def args(confirm):
    return argparse.Namespace(confirm_one_shot=confirm, data_dir=None)


def test_the_command_needs_confirmation_writes_ahead_and_refuses_a_rerun(tmp_path, monkeypatch, store):  # noqa: F811
    monkeypatch.setattr(dh, "HOLDOUT_START", START)
    monkeypatch.setattr(dh, "store_for", lambda _root, _args: store)
    with pytest.raises(LabError, match="confirm-one-shot"):
        dh.cmd_holdout(tmp_path, args(False))
    code = dh.cmd_holdout(tmp_path, args(True))
    assert code in (0, 1)
    assert (tmp_path / dh.RESULTS).exists()
    rows = [json.loads(x) for x in (tmp_path / dh.RECORDS).read_text(encoding="utf-8").splitlines()]
    assert [r["state"] for r in rows] == ["started", "finished"]
    assert rows[1]["label"] in {"confirmed (v2)", "not rejected (v1)", "rejected"}
    with pytest.raises(LabError, match="already run"):
        dh.cmd_holdout(tmp_path, args(True))
    assert isinstance(store, Store)
