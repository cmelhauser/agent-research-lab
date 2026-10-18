"""The third batch of signal agents: derived flags, legs, the study description and the report."""

import argparse

import numpy as np
import pandas as pd
from conftest import lab
from test_classical import prices
from test_ensemble import macro_frame, supply_frame

from lab.cli import EXIT_OK
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research import classical, ensemble_three, ensemble_two, portfolio


def shifted(frame, days):
    return frame.assign(**{AVAILABLE_AT: frame[AVAILABLE_AT] + pd.Timedelta(days=days)})


def test_ordered_sorts_and_keeps_availability():
    frame = macro_frame(5).iloc[::-1]
    out = ensemble_three.ordered(frame)
    assert out[EVENT_TIME].is_monotonic_increasing
    assert list(out.columns) == [EVENT_TIME, AVAILABLE_AT, "value"]
    assert out["value"].dtype == float


def test_pair_takes_the_difference_or_ratio_on_common_dates_and_the_later_availability():
    top, bottom = macro_frame(10, seed=1), shifted(macro_frame(10, seed=2), 3).iloc[2:]
    diff = ensemble_three.pair(top, "value", bottom, "value", "-")
    assert len(diff) == 8
    assert diff["value"].iloc[0] == top["value"].iloc[2] - bottom["value"].iloc[0]
    assert (diff[AVAILABLE_AT] == bottom[AVAILABLE_AT].to_numpy()).all()
    ratio = ensemble_three.pair(top, "value", bottom, "value", "/")
    assert ratio["value"].iloc[0] == top["value"].iloc[2] / bottom["value"].iloc[0]


def test_above_average_is_the_mirror_of_below_average():
    frame = macro_frame(300, seed=9)
    above = ensemble_three.above_average(frame, 100)
    below = ensemble_two.below_average(frame, 100)
    assert above.iloc[:99].eq(False).all()
    rising = frame.assign(value=np.linspace(1, 100, len(frame)))
    assert ensemble_three.above_average(rising, 100).iloc[-1]
    assert not (above & below).any()


def test_accelerating_needs_growth_above_its_own_recent_average():
    n = 80
    level = np.concatenate([np.linspace(100, 110, 40), 110 * np.exp(np.linspace(0, 0.8, 40))])
    frame = macro_frame(n).assign(value=level)
    flag = ensemble_three.accelerating(frame)
    assert flag.iloc[:23].eq(False).all()
    assert flag.iloc[-1]
    slowing = macro_frame(n).assign(
        value=np.concatenate([100 * np.exp(np.linspace(0, 0.8, 40)), np.full(40, 220.0)])
    )
    assert not ensemble_three.accelerating(slowing).iloc[-1]


def world(n=1800):
    btc, eth, xrp = prices(n, seed=1), prices(n, seed=2), prices(n, seed=3)
    day = btc[EVENT_TIME]
    gbtc = pd.DataFrame(
        {
            EVENT_TIME: day,
            AVAILABLE_AT: day + pd.Timedelta(days=1),
            "symbol": "GBTC",
            "adjclose": btc["close"].to_numpy()
            * np.exp(np.cumsum(np.random.default_rng(4).normal(0, 0.01, n))),
        }
    )
    inputs = {
        dataset: macro_frame(n + 400, seed=i) for i, dataset in enumerate(ensemble_three.MACRO, start=10)
    }
    inputs[ensemble_three.USDC] = supply_frame(n + 400, seed=20)
    inputs[ensemble_three.TOTAL] = supply_frame(n + 400, seed=21)
    inputs[ensemble_three.GBTC] = gbtc
    return btc, eth, xrp, inputs


def test_the_signal_table_has_one_flag_per_filter_agent():
    btc, _eth, _xrp, inputs = world()
    table = ensemble_three.signal_table(inputs, btc)
    assert list(table) == list(ensemble_three.AGENTS[:8])
    for series, flag in table.values():
        assert len(series) == len(flag)
        assert flag.dtype == bool


def test_legs_cover_the_candidate_and_every_agent_from_the_start_date():
    btc, eth, xrp, inputs = world()
    legs = ensemble_three.build_legs(btc, eth, xrp, inputs)
    assert list(legs) == [portfolio.CANDIDATE, *ensemble_three.AGENTS]
    assert len({len(leg.returns) for leg in legs.values()}) == 1
    assert all(leg.returns.index.min() >= ensemble_three.START for leg in legs.values())
    assert legs["three-coin"].held.between(0.0, 1.0).all()


def test_the_study_description_matches_the_pre_registration():
    study = ensemble_three.THIRD
    assert study.n_trials == 51
    assert len(study.agents) == 10
    assert "preregistration-ensemble-three" in study.prereg
    assert study.n_trials == 40 + len(study.agents) + 1


def test_report_end_to_end(tmp_path, capsys):
    store = Store(tmp_path / "data")
    btc, eth, xrp, inputs = world(1800)
    store.write(classical.DAILY, btc, [EVENT_TIME])
    store.write(portfolio.ETH_DAILY, eth, [EVENT_TIME])
    store.write(ensemble_three.XRP_DAILY, xrp, [EVENT_TIME])
    for dataset, frame in inputs.items():
        keys = ["symbol", EVENT_TIME] if "symbol" in frame else [EVENT_TIME]
        store.write(dataset, frame, keys)
    out = tmp_path / "e3.md"
    code = lab(tmp_path, "research", "--data-dir", str(store.root), "ensemble-three", "--out", str(out))
    assert code == EXIT_OK
    capsys.readouterr()
    text = out.read_text(encoding="utf-8")
    assert "third batch" in text
    assert "DSR at 51 trials" in text
    assert ensemble_three.ensemble_three_report(store, argparse.Namespace()).startswith(
        "# Ensemble study, third"
    )


def test_a_subset_of_agents_needs_only_their_own_inputs():
    btc, eth, _xrp, inputs = world()
    names = ("m2-accelerating", "usdc-share")
    needed = {k: inputs[k] for k in ("fred/M2SL", ensemble_three.USDC, ensemble_three.TOTAL)}
    legs = ensemble_three.build_legs(btc, eth, None, needed, names)
    assert list(legs) == [portfolio.CANDIDATE, *names]
    assert list(ensemble_three.signal_table(inputs, btc, ("gbtc-premium", "xrp-trend"))) == ["gbtc-premium"]
