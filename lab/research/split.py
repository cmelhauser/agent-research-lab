"""The boundary between research data and the locked holdout.

Everything that becomes available after `HOLDOUT_START` is reserved for the
final acceptance test (M6) and is never read while exploring. Cutting rows by
`available_at`, and computing forward returns only after the cut, means no
label ever reaches into the holdout either.
"""

from __future__ import annotations

import pandas as pd

from lab.data.store import AVAILABLE_AT

HOLDOUT_START = pd.Timestamp("2025-01-01", tz="UTC")


def training(frame: pd.DataFrame, column: str = AVAILABLE_AT) -> pd.DataFrame:
    """Rows fully known before the holdout begins."""
    return frame[frame[column] <= HOLDOUT_START].reset_index(drop=True)
