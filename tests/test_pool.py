"""The agent pool: merging legs and the orchestration of the study builders (builders are stubbed)."""

from types import SimpleNamespace

import pandas as pd
from test_classical import prices

from lab.data.store import Store
from lab.research import analog, ensemble, ensemble_three, ensemble_two, pool


def series(value, start="2019-05-01", days=800):
    index = pd.date_range(start, periods=days, freq="D", tz="UTC")
    return pd.Series(value, index=index)


def test_collect_keeps_the_first_copy_of_a_name_and_the_common_window():
    a = series(0.01)
    b = series(0.02, start="2019-07-01", days=500)
    frame = pool.collect([{"x": a, "y": b}, {"x": b}])
    assert frame["x"].iloc[0] == 0.01  # the first copy wins
    assert frame.index.min() == pd.Timestamp("2019-07-01", tz="UTC")  # the common days
    assert frame.index.max() < pool.HOLDOUT_START
    assert frame.index.min() >= pool.START


def test_agent_returns_gathers_every_builder(monkeypatch):
    btc, eth, xrp = prices(900, seed=1), prices(900, seed=2), prices(900, seed=3)

    def legs(*_args, **_kwargs):
        return {
            "candidate": SimpleNamespace(returns=series(0.001)),
            "new": SimpleNamespace(returns=series(0.002)),
        }

    store = SimpleNamespace(read=lambda dataset: pd.DataFrame({"available_at": []}))
    monkeypatch.setattr(ensemble_three, "load", lambda *_a: (btc, eth, xrp, {}))
    monkeypatch.setattr(pool, "training", lambda frame: frame)
    monkeypatch.setattr(pool, "etf_prices", lambda *_a: {})
    monkeypatch.setattr(
        pool, "build_returns", lambda *a: pd.DataFrame({name: series(0.003) for name in pool.SLEEVES})
    )
    monkeypatch.setattr(analog, "load", lambda *_a: ({}, {}))
    for module in (ensemble_two, ensemble, ensemble_three, analog):
        monkeypatch.setattr(module, "build_legs", legs)
    frame = pool.agent_returns(store)
    assert {"incumbent", "candidate", "new", *pool.SLEEVES} == set(frame.columns)
    assert frame.notna().all().all()
    assert frame.index.max() < pool.HOLDOUT_START
    everything = pool.agent_returns(store, cut=lambda f: f, end=None)
    assert len(everything) >= len(frame)


def test_collect_without_an_end_keeps_the_later_days():
    assert pool.collect([{"x": series(0.01, days=2500)}], end=None).index.max() > pool.HOLDOUT_START


def test_etf_prices_stop_before_the_holdout(monkeypatch):
    index = pd.date_range("2024-06-01", periods=400, freq="D", tz="UTC")
    monkeypatch.setattr(pool, "load_prices", lambda _s, _t: pd.Series(1.0, index=index))
    out = pool.etf_prices(Store("unused"))
    assert out
    assert all(p.index.max() < pool.HOLDOUT_START for p in out.values())
    assert all(p.index.max() > pool.HOLDOUT_START for p in pool.etf_prices(Store("unused"), None).values())


def test_agent_book_returns_positions_beside_returns(monkeypatch):
    held = series(0.5)

    def legs(*_args, **_kwargs):
        return {
            "a": SimpleNamespace(returns=series(0.001), held=held),
            "b": SimpleNamespace(returns=series(0.002), held=held),
        }

    btc, eth, xrp = prices(900, seed=1), prices(900, seed=2), prices(900, seed=3)
    store = SimpleNamespace(read=lambda dataset: pd.DataFrame({"available_at": []}))
    monkeypatch.setattr(ensemble_three, "load", lambda *_a: (btc, eth, xrp, {}))
    monkeypatch.setattr(pool, "training", lambda frame: frame)
    monkeypatch.setattr(analog, "load", lambda *_a: ({}, {}))
    monkeypatch.setattr(
        pool, "leg_from_position", lambda *_a: SimpleNamespace(returns=series(0.003), held=held)
    )
    for module in (ensemble_two, ensemble, ensemble_three, analog):
        monkeypatch.setattr(module, "build_legs", legs)
    returns, positions = pool.agent_book(store)
    assert returns.columns.tolist() == positions.columns.tolist()
    assert {"incumbent", "a", "b"} == set(returns.columns)
    assert positions.index.equals(returns.index)
    assert (positions == 0.5).all().all()
