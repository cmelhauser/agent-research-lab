"""The boundaries between development, validation and the locked holdout.

- Development (before `VALIDATION_START`): free to explore, and what builders see.
- Validation (`VALIDATION_START` to `HOLDOUT_START`): scored by the eval suite on
  every trial, so it is spent gradually and every score counts toward the
  Deflated Sharpe trial total. It is not pristine: the M5 timeframe scan used it.
- Holdout (`HOLDOUT_START` on): reserved for the final acceptance test, run once.

Everything that becomes available after `HOLDOUT_START` is never read while exploring. Cutting rows by
`available_at`, and computing forward returns only after the cut, means no
label ever reaches into the holdout either.
"""

from __future__ import annotations

import pandas as pd

from lab.data.store import AVAILABLE_AT

VALIDATION_START = pd.Timestamp("2023-01-01", tz="UTC")
HOLDOUT_START = pd.Timestamp("2025-01-01", tz="UTC")


def training(frame: pd.DataFrame, column: str = AVAILABLE_AT) -> pd.DataFrame:
    """Rows fully known before the holdout begins."""
    return frame[frame[column] <= HOLDOUT_START].reset_index(drop=True)


def development(frame: pd.DataFrame, column: str = AVAILABLE_AT) -> pd.DataFrame:
    """Rows fully known before validation begins."""
    return frame[frame[column] <= VALIDATION_START].reset_index(drop=True)
