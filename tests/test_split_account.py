"""The fixed coin split through the simulator: loading, positions, account paths and the report."""

import numpy as np
import pytest
from conftest import lab
from test_classical import prices
from test_prop import funding_frame, hourly_frame

from lab.cli import EXIT_OK
from lab.data.store import EVENT_TIME, Store
from lab.research import altcoins, split_account


def build(root, days=2200):
    store = Store(root / "data")
    for i, dataset in enumerate(altcoins.COIN_DATASETS.values(), start=1):
        store.write(dataset, prices(days, seed=i), [EVENT_TIME])
    for dataset in split_account.HOURLY.values():
        store.write(dataset, hourly_frame("2018-01-01", days, -0.02), [EVENT_TIME])
    for dataset in split_account.FUNDING.values():
        store.write(dataset, funding_frame("2018-01-01", days, 0.0001), [EVENT_TIME])
    return store


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return build(tmp_path_factory.mktemp("split"))


@pytest.fixture(scope="module")
def inputs(store):
    return split_account.load(store)


def test_load_cuts_at_the_holdout_and_starts_with_the_study(inputs):
    assert inputs.index.min() >= altcoins.START
    assert inputs.index.max() < split_account.HOLDOUT_START
    assert set(inputs.bars) == set(split_account.WEIGHTS)
    assert all(frame[EVENT_TIME].max() < split_account.HOLDOUT_START for frame in inputs.bars.values())


def test_positions_are_the_weight_times_the_rule_or_the_weight_held(inputs):
    bars = inputs.bars["ETH-USD"]
    hold = split_account.position("buy and hold", "ETH-USD", bars)
    assert (hold == 0.2).all()
    trend = split_account.position("trend rules", "ETH-USD", bars)
    assert trend.max() <= 0.2 + 1e-12
    assert trend.min() >= 0.0


def test_account_paths_hold_the_whole_account_and_scale_with_size(inputs):
    paths = split_account.account_paths(inputs, "buy and hold")
    assert len(paths.daily) == len(inputs.index)
    with_data = ~np.isnan(paths.lows).all(axis=1)
    assert np.nanmin(paths.lows[with_data]) < 0
    assert (paths.funding[with_data] >= 0).all()
    half = paths.scaled(0.5)
    assert np.allclose(half.daily, paths.daily * 0.5)


def test_rows_cover_every_layer_set_and_size(inputs):
    paths = split_account.account_paths(inputs, "trend rules")
    rows = split_account.rows_for("trend rules", paths)
    assert len(rows) == len(split_account.LAYERS) * len(split_account.SIZES)
    typical = split_account.typical_rows("trend rules", paths)
    assert len(typical) == len(rows)
    assert all(len(r) == len(split_account.HEADERS) for r in rows + typical)
    short = split_account.Inputs(inputs.bars, inputs.hourly, inputs.funding, inputs.index[:200])
    short_paths = split_account.account_paths(short, "buy and hold")
    assert not split_account.typical_rows("buy and hold", short_paths)


def test_report_end_to_end(tmp_path, capsys, store):
    out = tmp_path / "s.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "split-account", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    for heading in ("# A fixed coin split", "## Weak quartile", "## One typical shape"):
        assert heading in text
