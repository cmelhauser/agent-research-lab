"""Truncation invariance of the studies' signals (Hypothesis): a flag on day t never uses days after t.

For random series and any cut, the flag computed on the first `cut` days equals the flag computed on all days
over those same days. A lag that is off by one in the wrong direction (a feature of day t used on day t) fails
the shifted-value test: changing the value of the last day must not change any earlier or equal day's flag
beyond the lag.
"""

import numpy as np
import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from lab.research import derivs_filters, memory_vn, onchain_filters

SETTINGS = settings(max_examples=40, deadline=None, derandomize=True)
cases = st.tuples(st.integers(0, 10_000), st.integers(150, 400), st.integers(100, 399))


def raw_frame(seed: int, n: int, columns: tuple[str, ...]) -> pd.DataFrame:
    """Random positive daily features with a few extreme prints."""
    rng = np.random.default_rng(seed)
    index = pd.date_range("2020-01-01", periods=n, freq="D", tz="UTC")
    data = {c: 1.0 + np.abs(np.cumsum(rng.normal(0, 0.05, n))) + rng.normal(0, 0.1, n) ** 2 for c in columns}
    return pd.DataFrame(data, index=index)


@SETTINGS
@given(cases, st.sampled_from(derivs_filters.variants()))
def test_a_perpetual_market_flag_is_truncation_invariant(case, variant):
    seed, n, cut = case
    cut = min(cut, n - 1)
    raw = raw_frame(seed, n, ("funding", "basis", "oi", "longs", "taker"))
    whole = derivs_filters.flag(raw, variant)
    part = derivs_filters.flag(raw.iloc[:cut], variant)
    assert whole.iloc[:cut].equals(part)


@SETTINGS
@given(cases, st.sampled_from(onchain_filters.variants()))
def test_an_on_chain_flag_is_truncation_invariant(case, variant):
    seed, n, cut = case
    cut = min(cut, n - 1)
    raw = raw_frame(seed, n, ("mvrv", "mvrv_pct", "netflow", "supply", "active", "hash", "fees"))
    whole = onchain_filters.flag(raw, variant)
    part = onchain_filters.flag(raw.iloc[:cut], variant)
    assert whole.iloc[:cut].equals(part)


@SETTINGS
@given(cases, st.sampled_from(derivs_filters.variants()))
def test_a_flag_never_reads_the_value_of_its_own_day(case, variant):
    seed, n, _cut = case
    raw = raw_frame(seed, n, ("funding", "basis", "oi", "longs", "taker"))
    changed = raw.copy()
    changed.iloc[-1] = changed.iloc[-1] * 50.0 + 100.0  # an extreme print on the last day
    before, after = derivs_filters.flag(raw, variant), derivs_filters.flag(changed, variant)
    assert before.iloc[-1] == after.iloc[-1]  # the last day's flag cannot see the last day's value


@SETTINGS
@given(st.integers(0, 10_000), st.integers(80, 300), st.integers(50, 299))
def test_the_memory_scale_is_truncation_invariant_and_ignores_the_current_day(seed, n, cut):
    cut = min(cut, n - 1)
    rng = np.random.default_rng(seed)
    frame = pd.DataFrame(rng.normal(0, 0.01, (n, 3)), columns=["a", "b", "c"])
    whole = memory_vn.trailing_scale(frame)
    pd.testing.assert_frame_equal(whole.iloc[:cut], memory_vn.trailing_scale(frame.iloc[:cut]))
    frame.iloc[-1] = 5.0
    pd.testing.assert_series_equal(whole.iloc[-1], memory_vn.trailing_scale(frame).iloc[-1])
