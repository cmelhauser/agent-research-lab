"""Point-in-time joins and look-ahead assertions."""

from __future__ import annotations

import pandas as pd

from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError, LookAheadError


def assert_point_in_time(frame: pd.DataFrame, decision_col: str, available_col: str = AVAILABLE_AT) -> None:
    """Raise if any feature value became available at or after its decision time."""
    joined = frame[frame[available_col].notna()]
    leaks = joined[joined[available_col] >= joined[decision_col]]
    if not leaks.empty:
        first = leaks.iloc[0]
        raise LookAheadError(
            f"{len(leaks)} rows use data not yet available, e.g. decision at {first[decision_col]} "
            f"uses a value available at {first[available_col]}"
        )


def asof_join(
    decisions: pd.DataFrame, decision_col: str, features: pd.DataFrame, prefix: str
) -> pd.DataFrame:
    """Attach to each decision the latest feature row available strictly before it.

    Feature columns are prefixed (e.g. "spot_close"), including the feature's
    own event_time and available_at, so every joined value stays auditable.
    """
    if not prefix:
        raise DataError("asof_join needs a non-empty column prefix")
    left = decisions.copy()
    left[decision_col] = utc(left[decision_col]).to_numpy()
    left["_row"] = range(len(left))  # callers re-attach the result by position, so the input order is kept
    left = left.sort_values(decision_col, kind="stable")
    right = features.rename(columns={c: f"{prefix}_{c}" for c in features.columns})
    right_key = f"{prefix}_{AVAILABLE_AT}"
    # Rows published together share an availability time (FRED releases a week at once). Order them by the
    # period they describe, so "the latest row" is the newest observation, whatever the sort algorithm does.
    right = right.sort_values([right_key, f"{prefix}_{EVENT_TIME}"], kind="stable")
    merged = pd.merge_asof(
        left,
        right,
        left_on=decision_col,
        right_on=right_key,
        direction="backward",
        allow_exact_matches=False,
    )
    assert_point_in_time(merged, decision_col, right_key)
    if (merged[f"{prefix}_{EVENT_TIME}"] > merged[decision_col]).any():
        raise LookAheadError(f"{prefix}: a joined value describes a period after its decision time")
    return merged.sort_values("_row", kind="stable").drop(columns="_row").reset_index(drop=True)
