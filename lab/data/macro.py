"""Macro series from FRED/ALFRED, stamped with their first-release dates.

Point-in-time correctness: `output_type=4` asks ALFRED for each observation's
*initial release* (its vintage), not today's revised value. An observation is
treated as available the day after its first release date, which is
conservative: FRED gives release dates, not times.

Needs a free FRED API key (FRED_API_KEY), which you create yourself at
fred.stlouisfed.org. The key is sent as a query parameter; HttpClient keeps
query strings out of error messages.
"""

from __future__ import annotations

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

FRED_API = "https://api.stlouisfed.org/fred/series/observations"
RELEASE_LAG = pd.Timedelta(days=1)
FRED_KEY = ["series", EVENT_TIME]
# Default set from docs/research/data-sources.md.
DEFAULT_SERIES = ("DTWEXBGS", "DGS2", "DGS10", "EFFR", "M2SL", "CPIAUCSL", "NFCI", "VIXCLS", "NASDAQCOM")


def fred_series(client: HttpClient, series: str, api_key: str, start: str = "2010-01-01") -> pd.DataFrame:
    """First-release observations of one FRED series from `start`."""
    if not api_key:
        raise DataError("FRED needs an API key: create one at fred.stlouisfed.org and set FRED_API_KEY")
    data = client.get_json(
        FRED_API,
        {
            "series_id": series,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start,
            "realtime_start": "1776-07-04",
            "realtime_end": "9999-12-31",
            "output_type": 4,
        },
    )
    if not isinstance(data, dict) or "observations" not in data:
        message = data.get("error_message", "") if isinstance(data, dict) else ""
        raise DataError(f"FRED {series}: unexpected response {message or str(data)[:200]}")
    rows = [o for o in data["observations"] if o.get("value") not in (".", "", None)]
    return pd.DataFrame(
        {
            EVENT_TIME: utc([o["date"] for o in rows]),
            AVAILABLE_AT: utc([o["realtime_start"] for o in rows]) + RELEASE_LAG,
            "series": series,
            "value": [float(o["value"]) for o in rows],
        }
    )
