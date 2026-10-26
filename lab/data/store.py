"""Point-in-time Parquet store: one file per dataset, plus a content-hash manifest."""

from __future__ import annotations

import fcntl
import hashlib
import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from lab.errors import DataError

EVENT_TIME = "event_time"
AVAILABLE_AT = "available_at"
TIME_DTYPE = "datetime64[us, UTC]"
DATASET_NAME = re.compile(r"^[a-z0-9_]+(/[A-Za-z0-9_.-]+)*$")
MANIFEST = "manifest.json"


def utc(values, unit: str | None = None) -> pd.Series:
    """Convert to tz-aware UTC timestamps at microsecond resolution.

    Strings may mix ISO 8601 forms (with or without fractional seconds, "T" or
    a space); without format="ISO8601", pandas would guess one format from the
    first value and fail on the rest.
    """
    parsed = (
        pd.to_datetime(values, unit=unit, utc=True)
        if unit
        else pd.to_datetime(values, utc=True, format="ISO8601")
    )
    return pd.Series(parsed).astype(TIME_DTYPE)


def validate(frame: pd.DataFrame, key: list[str]) -> None:
    """Every row needs UTC event_time <= available_at, and the key columns must exist."""
    missing = {EVENT_TIME, AVAILABLE_AT, *key} - set(frame.columns)
    if missing:
        raise DataError(f"frame is missing columns {sorted(missing)}")
    for col in (EVENT_TIME, AVAILABLE_AT):
        if str(frame[col].dtype) != TIME_DTYPE:
            raise DataError(f"{col} must be {TIME_DTYPE}, got {frame[col].dtype}")
        if frame[col].isna().any():
            raise DataError(f"{col} has missing values")
    if (frame[AVAILABLE_AT] < frame[EVENT_TIME]).any():
        raise DataError("available_at is earlier than event_time for some rows")


class Store:
    """Datasets live at <root>/<dataset>.parquet, e.g. coinbase/candles/BTC-USD/3600.

    Writes merge with what's stored and keep the *first* version of each key:
    a value recorded earlier is what was actually known at the time, so later
    revisions from a source never overwrite history.
    """

    def __init__(self, root: Path):
        """A store rooted at `root` (created on first write)."""
        self.root = root

    def path(self, dataset: str) -> Path:
        """Parquet file for a dataset name."""
        if not DATASET_NAME.match(dataset):
            raise DataError(f"invalid dataset name {dataset!r}")
        return self.root / f"{dataset}.parquet"

    @contextmanager
    def _locked(self) -> Iterator[None]:
        """A cross-process lock on the store while a write is made."""
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".lock").open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def write(self, dataset: str, frame: pd.DataFrame, key: list[str]) -> int:
        """Merge rows into a dataset. Returns the number of new rows."""
        validate(frame, key)
        path = self.path(dataset)
        with self._locked():
            existing = pd.read_parquet(path) if path.exists() else frame.iloc[0:0]
            merged = (
                pd.concat([existing, frame], ignore_index=True)
                .drop_duplicates(subset=key, keep="first")
                .sort_values([EVENT_TIME, *key])
                .reset_index(drop=True)
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".parquet.tmp")
            merged.to_parquet(tmp, index=False)
            tmp.replace(path)
            self._record(dataset, merged, path)
        return len(merged) - len(existing)

    def read(self, dataset: str, as_of: datetime | None = None) -> pd.DataFrame:
        """Load a dataset, optionally only rows available strictly before `as_of` (the point-in-time rule)."""
        path = self.path(dataset)
        if not path.exists():
            raise DataError(f"dataset {dataset!r} has not been fetched")
        frame = pd.read_parquet(path)
        if as_of is not None:
            frame = frame[frame[AVAILABLE_AT] < pd.Timestamp(as_of)].reset_index(drop=True)
        return frame

    def manifest(self) -> dict:
        """Per-dataset row counts, time ranges, and file hashes."""
        path = self.root / MANIFEST
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def _record(self, dataset: str, frame: pd.DataFrame, path: Path) -> None:
        """Record a dataset's size, range and SHA-256 hash in the manifest."""
        manifest = self.manifest()
        manifest[dataset] = {
            "rows": len(frame),
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "first_event": frame[EVENT_TIME].min().isoformat(),
            "last_event": frame[EVENT_TIME].max().isoformat(),
            "updated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        tmp = self.root / f"{MANIFEST}.tmp"
        tmp.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(self.root / MANIFEST)
