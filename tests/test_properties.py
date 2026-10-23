"""Laws the lab relies on, stated once and tried on many generated inputs (Hypothesis).

Each test names an invariant that an ordinary example test can pass while the law is broken: deposits are not
gains, a sell never exceeds the holding, the value of an attempt never falls below the lost fee, a join does
not depend on row order. The generators include ties, zeros, first-bar losses and tiny and large values.
"""

import math

import numpy as np
import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from lab.backtest.metrics import max_drawdown
from lab.data.pit import asof_join
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.execution import executor
from lab.execution.broker import Balances
from lab.paper import pilot
from lab.research.allocator import value_of

SETTINGS = settings(max_examples=60, deadline=None, derandomize=True)
returns = st.lists(st.floats(min_value=-0.6, max_value=1.0, allow_nan=False), min_size=1, max_size=40)
amounts = st.floats(min_value=0.01, max_value=1e6, allow_nan=False, allow_infinity=False)


@SETTINGS
@given(returns)
def test_a_drawdown_is_a_fraction_that_includes_a_loss_on_the_first_bar(values):
    series = pd.Series(values)
    drawdown = max_drawdown(series)
    assert 0.0 <= drawdown <= 1.0
    assert drawdown >= -values[0] - 1e-12 or values[0] >= 0
    assert max_drawdown(pd.concat([pd.Series([0.0, 0.0]), series], ignore_index=True)) == drawdown


@SETTINGS
@given(
    st.lists(st.floats(min_value=-0.3, max_value=0.5, allow_nan=False), min_size=2, max_size=30),
    st.lists(st.floats(min_value=0.0, max_value=500.0, allow_nan=False), min_size=30, max_size=30),
)
def test_a_deposit_never_looks_like_a_gain_in_the_value_index(moves, deposits):
    days = pd.date_range("2026-01-01", periods=len(moves), tz="UTC")
    equity, path, flows = 100.0, [], {}
    for i, move in enumerate(moves):
        equity = equity * (1.0 + move) + (deposits[i] if i else 0.0)
        path.append(equity)
        if i and deposits[i]:
            flows[days[i]] = deposits[i]
    nav = pilot.nav_path(pd.Series(path, index=days), pd.Series(flows, dtype=float))
    assert nav.iloc[-1] == np.prod([1.0 + m for m in moves[1:]]) or math.isclose(
        nav.iloc[-1], float(np.prod([1.0 + m for m in moves[1:]])), rel_tol=1e-9, abs_tol=1e-9
    )


event = st.one_of(
    st.builds(lambda usd: {"kind": "deposit", "time": "2026-09-20T00:00:00+00:00", "usd": usd}, amounts),
    st.builds(
        lambda qty, price, fee, sell: {
            "kind": "fill",
            "time": "2026-09-21T00:00:00+00:00",
            "product": "BTC-USD",
            "side": "sell" if sell else "buy",
            "qty": qty,
            "price": price,
            "fee": fee,
        },
        st.floats(min_value=0.001, max_value=10.0),
        st.floats(min_value=1.0, max_value=1e5),
        st.floats(min_value=0.0, max_value=50.0),
        st.booleans(),
    ),
)


@SETTINGS
@given(st.lists(event, min_size=1, max_size=12), st.randoms(use_true_random=False))
def test_holdings_do_not_depend_on_the_order_the_events_were_written(events, random):
    shuffled = list(events)
    random.shuffle(shuffled)
    a, b = pilot.holdings(events), pilot.holdings(shuffled)
    assert math.isclose(a.cash, b.cash, rel_tol=1e-9, abs_tol=1e-6)
    assert math.isclose(a.qty["BTC-USD"], b.qty["BTC-USD"], rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(a.deposited, b.deposited, rel_tol=1e-9, abs_tol=1e-6)


def allow(_rules, _state, _order):
    return {"allowed": True, "reason": "ok"}


@SETTINGS
@given(
    st.floats(min_value=20.0, max_value=1e5),
    st.lists(st.floats(min_value=0.0, max_value=3.0), min_size=3, max_size=3),
    st.lists(st.floats(min_value=0.0, max_value=1.0), min_size=3, max_size=3),
)
def test_an_order_sheet_sells_first_never_sells_more_than_is_held_and_never_trades_dust(
    equity, qty_share, book
):
    prices = {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}
    qty = {p: share * equity / 3 / prices[p] for p, share in zip(prices, qty_share, strict=True)}
    held = pilot.Holdings(0.0, qty, equity)
    status = pilot.Status(equity, equity, equity, equity, held, prices)
    orders = pilot.order_sheet(status, dict(zip(prices, book, strict=True)), allow)
    sides = [o.side for o in orders]
    assert sides == sorted(sides, key=lambda s: s != "sell")
    for o in orders:
        assert o.notional >= pilot.MIN_FLAT - 1e-9
        if o.side == "sell":
            assert o.notional <= qty[o.product] * prices[o.product] + 1e-6


@SETTINGS
@given(
    st.floats(min_value=0.0, max_value=1.0),
    st.floats(min_value=-1e4, max_value=1e4),
    st.integers(min_value=1000, max_value=200_000),
    st.floats(min_value=0.0, max_value=1e4),
    st.floats(min_value=0.0, max_value=1.0),
)
def test_the_value_of_an_attempt_never_falls_below_the_lost_fee(p_pass, income, size, fee, split):
    value = value_of(size, fee, p_pass, income, split)
    assert value is not None
    assert value >= -fee - 1e-9


@SETTINGS
@given(
    st.lists(st.tuples(st.integers(0, 6), st.integers(0, 6), st.floats(-100, 100)), min_size=1, max_size=15),
    st.randoms(use_true_random=False),
)
def test_a_point_in_time_join_does_not_depend_on_the_order_of_the_feature_rows(rows, random):
    base = pd.Timestamp("2026-01-01", tz="UTC")
    features = pd.DataFrame(
        {
            EVENT_TIME: utc(pd.Series([base + pd.Timedelta(days=e) for e, _, _ in rows])),
            AVAILABLE_AT: utc(pd.Series([base + pd.Timedelta(days=max(e, a)) for e, a, _ in rows])),
            "value": [v for _, _, v in rows],
        }
    )
    decisions = pd.DataFrame({"t": [base + pd.Timedelta(days=d, hours=1) for d in range(0, 9)]})
    shuffled = features.sample(frac=1.0, random_state=random.randint(0, 10_000)).reset_index(drop=True)
    first = asof_join(decisions, "t", features.drop_duplicates(subset=[EVENT_TIME, AVAILABLE_AT]), "f")
    second = asof_join(decisions, "t", shuffled.drop_duplicates(subset=[EVENT_TIME, AVAILABLE_AT]), "f")
    assert first[f"f_{EVENT_TIME}"].equals(second[f"f_{EVENT_TIME}"])
    assert (first["f_" + AVAILABLE_AT].dropna() < first["t"].loc[first["f_" + AVAILABLE_AT].notna()]).all()


@SETTINGS
@given(amounts, st.floats(min_value=0.0, max_value=100.0))
def test_balances_that_equal_the_log_never_raise_a_mismatch(cash, qty):
    events = [
        {"kind": "deposit", "time": "2026-09-20T00:00:00+00:00", "usd": cash + qty * 100.0},
        {
            "kind": "fill",
            "time": "2026-09-21T00:00:00+00:00",
            "product": "BTC-USD",
            "side": "buy",
            "qty": qty,
            "price": 100.0,
            "fee": 0.0,
        },
    ]
    held = pilot.holdings(events)
    exact = Balances(held.cash, dict(held.qty))
    assert executor.mismatch(events, exact, {"BTC-USD": 100.0, "ETH-USD": 10.0, "SOL-USD": 50.0}) is None
