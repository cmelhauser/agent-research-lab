"""Point-in-time joins never hand a decision data from its own moment or later."""

import pandas as pd
import pytest

from lab.data.pit import asof_join, assert_point_in_time
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError, LookAheadError


def features():
    event = utc(["2026-01-01T00:00Z", "2026-01-01T01:00Z", "2026-01-01T02:00Z"])
    return pd.DataFrame(
        {EVENT_TIME: event, AVAILABLE_AT: event + pd.Timedelta(hours=1), "close": [1.0, 2.0, 3.0]}
    )


def test_asof_join_is_strictly_backward():
    decisions = pd.DataFrame(
        {"t": pd.to_datetime(["2026-01-01T00:30Z", "2026-01-01T02:00Z", "2026-01-01T02:30Z"], utc=True)}
    )
    joined = asof_join(decisions, "t", features(), "spot")
    # 00:30: nothing available yet. 02:00: the bar available *at* 02:00 is excluded
    # (can't trade on it at the same instant), so the 00:00 bar (available 01:00) is used.
    assert joined["spot_close"].isna().tolist() == [True, False, False]
    assert joined["spot_close"].tolist()[1:] == [1.0, 2.0]
    assert "spot_available_at" in joined.columns


def test_asof_join_needs_prefix():
    with pytest.raises(DataError, match="prefix"):
        asof_join(pd.DataFrame({"t": []}), "t", features(), "")


def test_asof_join_rejects_features_describing_the_future():
    bad = features()
    bad[EVENT_TIME] = bad[EVENT_TIME] + pd.Timedelta(hours=5)  # invalid: event after availability
    decisions = pd.DataFrame({"t": pd.to_datetime(["2026-01-01T03:30Z"], utc=True)})
    with pytest.raises(LookAheadError, match="period after its decision"):
        asof_join(decisions, "t", bad, "spot")


def test_assert_point_in_time():
    ok = pd.DataFrame(
        {"t": utc(["2026-01-01T02:00Z", "2026-01-01T03:00Z"]), AVAILABLE_AT: utc(["2026-01-01T01:00Z", None])}
    )
    assert_point_in_time(ok, "t")
    leak = ok.assign(**{AVAILABLE_AT: utc(["2026-01-01T02:00Z", "2026-01-01T01:00Z"])})
    with pytest.raises(LookAheadError, match="1 rows use data not yet available"):
        assert_point_in_time(leak, "t")


def weekly_batch(n=60):
    """Daily observations published together (one shared availability time), in shuffled row order."""
    event = utc(pd.date_range("2026-01-01", periods=n, freq="D", tz="UTC"))
    frame = pd.DataFrame({EVENT_TIME: event, AVAILABLE_AT: utc(["2026-03-15T00:00Z"] * n), "close": range(n)})
    return frame.sample(frac=1.0, random_state=3).reset_index(drop=True)


def test_rows_published_together_resolve_to_the_newest_observation_whatever_the_row_order():
    decisions = pd.DataFrame({"t": pd.to_datetime(["2026-03-16T00:00Z"], utc=True)})
    joined = asof_join(decisions, "t", weekly_batch(), "dxy")
    assert joined["dxy_close"].iloc[0] == 59  # the newest observation, not an arbitrary one from the batch
    assert joined["dxy_event_time"].iloc[0] == pd.Timestamp("2026-03-01", tz="UTC")


def test_the_joined_rows_keep_the_order_of_the_decisions_that_were_given():
    stamps = ["2026-01-01T02:30Z", "2026-01-01T00:30Z", "2026-01-01T02:00Z"]  # not in time order
    decisions = pd.DataFrame({"t": pd.to_datetime(stamps, utc=True), "tag": ["a", "b", "c"]})
    joined = asof_join(decisions, "t", features(), "spot")
    assert joined["tag"].tolist() == ["a", "b", "c"]
    assert joined["spot_close"].isna().tolist() == [False, True, False]
