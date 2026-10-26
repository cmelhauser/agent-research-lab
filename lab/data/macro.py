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
VINTAGES_API = "https://api.stlouisfed.org/fred/series/vintagedates"
MAX_VINTAGES = 2000  # FRED's per-request limit for JSON
VINTAGE_PAGE = 10000
RELEASE_LAG = pd.Timedelta(days=1)
FRED_KEY = ["series", EVENT_TIME]
# Default set from docs/research/data-sources.md.
DEFAULT_SERIES = ("DTWEXBGS", "DGS2", "DGS10", "EFFR", "M2SL", "CPIAUCSL", "NFCI", "VIXCLS", "NASDAQCOM")


def _get(client: HttpClient, url: str, series: str, params: dict, field: str) -> dict:
    """One FRED request, checked to be a JSON object that holds the expected field."""
    data = client.get_json(url, params)
    if not isinstance(data, dict) or field not in data:
        message = data.get("error_message", "") if isinstance(data, dict) else ""
        raise DataError(f"FRED {series}: unexpected response {message or str(data)[:200]}")
    return data


def vintage_dates(client: HttpClient, series: str, api_key: str) -> list[str]:
    """Every date on which FRED published a new version (vintage) of the series."""
    dates: list[str] = []
    while True:
        params = {"series_id": series, "api_key": api_key, "file_type": "json", "offset": len(dates)}
        page = _get(client, VINTAGES_API, series, {**params, "limit": VINTAGE_PAGE}, "vintage_dates")
        dates.extend(page["vintage_dates"])
        if not page["vintage_dates"] or len(dates) >= int(page.get("count", len(dates))):
            return dates


def fred_series(client: HttpClient, series: str, api_key: str, start: str = "2010-01-01") -> pd.DataFrame:
    """First-release observations of one FRED series from `start`.

    FRED allows at most MAX_VINTAGES vintages per request, and daily series
    have thousands, so the real-time period is split into windows of that
    many vintages. `output_type=4` returns only observations first released
    inside each window; the earliest release per date is kept regardless.
    """
    api_key = api_key.strip()
    if not api_key:
        raise DataError("FRED needs an API key: create one at fred.stlouisfed.org and set FRED_API_KEY")
    vintages = vintage_dates(client, series, api_key)
    if not vintages:
        raise DataError(f"FRED {series}: no vintage dates; is the series ID right?")
    first_release: dict[str, dict] = {}
    for i in range(0, len(vintages), MAX_VINTAGES):
        window = vintages[i : i + MAX_VINTAGES]
        params = {
            "series_id": series,
            "api_key": api_key,
            "file_type": "json",
            "observation_start": start,
            "realtime_start": window[0],
            "realtime_end": window[-1],
            "output_type": 4,
        }
        for obs in _get(client, FRED_API, series, params, "observations")["observations"]:
            seen = first_release.get(obs["date"])
            if seen is None or obs["realtime_start"] < seen["realtime_start"]:
                first_release[obs["date"]] = obs
    rows = sorted(
        (o for o in first_release.values() if o.get("value") not in (".", "", None)), key=lambda o: o["date"]
    )
    event = utc([o["date"] for o in rows])
    released = utc([o["realtime_start"] for o in rows])
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            # Some daily series (e.g. VIXCLS) publish a holiday's placeholder value
            # in the release before the holiday; a date's value is never usable
            # before that date.
            AVAILABLE_AT: released.where(released >= event, event) + RELEASE_LAG,
            "series": series,
            "value": [float(o["value"]) for o in rows],
        }
    )
