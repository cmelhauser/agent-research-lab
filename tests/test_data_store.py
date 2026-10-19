"""Point-in-time Parquet store: validation, first-write-wins merges, as-of reads, manifest."""

import pandas as pd
import pytest

from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store, utc, validate
from lab.errors import DataError


def frame(hours, value=1.0, lag_h=1):
    event = utc([f"2026-01-01T{h:02d}:00Z" for h in hours])
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + pd.Timedelta(hours=lag_h),
            "symbol": "BTC",
            "value": value,
        }
    )


KEY = ["symbol", EVENT_TIME]


def test_utc():
    s = utc([0], unit="s")
    assert str(s.dtype) == "datetime64[us, UTC]"
    assert s[0] == pd.Timestamp("1970-01-01", tz="UTC")


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda f: f.drop(columns=["symbol"]), "missing columns"),
        (lambda f: f.assign(event_time=f[EVENT_TIME].dt.tz_localize(None)), "must be datetime64"),
        (
            lambda f: f.assign(available_at=pd.Series([pd.NaT, pd.NaT], dtype="datetime64[us, UTC]")),
            "missing",
        ),
        (lambda f: f.assign(available_at=f[EVENT_TIME] - pd.Timedelta(hours=1)), "earlier than event_time"),
    ],
)
def test_validate_rejects(mutate, message):
    with pytest.raises(DataError, match=message):
        validate(mutate(frame([0, 1])), KEY)


def test_dataset_names(tmp_path):
    store = Store(tmp_path)
    assert store.path("coinbase/candles/BTC-USD/3600") == tmp_path / "coinbase/candles/BTC-USD/3600.parquet"
    for bad in ("../escape", "/abs", "Upper/x", "a//b"):
        with pytest.raises(DataError, match="invalid dataset name"):
            store.path(bad)


def test_write_merges_keeping_first_version(tmp_path):
    store = Store(tmp_path / "data")
    assert store.manifest() == {}
    assert store.write("t/x", frame([0, 1], value=1.0), KEY) == 2
    # Overlapping refetch with revised values: only hour 2 is new, hour 1 keeps its first value.
    assert store.write("t/x", frame([1, 2], value=9.0), KEY) == 1
    stored = store.read("t/x")
    assert list(stored["value"]) == [1.0, 1.0, 9.0]
    entry = store.manifest()["t/x"]
    assert entry["rows"] == 3
    assert entry["last_event"].startswith("2026-01-01T02:00")
    assert len(entry["sha256"]) == 64


def test_read_as_of(tmp_path):
    store = Store(tmp_path)
    store.write("t/x", frame([0, 1, 2]), KEY)
    # Hour 1's row becomes available at 02:00.
    assert len(store.read("t/x", as_of=pd.Timestamp("2026-01-01T02:00:01Z"))) == 2
    assert len(store.read("t/x", as_of=pd.Timestamp("2026-01-01T02:00Z"))) == 1  # strictly before


def test_read_missing(tmp_path):
    with pytest.raises(DataError, match="has not been fetched"):
        Store(tmp_path).read("t/none")
