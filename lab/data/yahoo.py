"""Daily stock prices and dividends from Yahoo Finance's public chart endpoint.

This endpoint is unofficial and has no published terms or SLA, so use it gently (one request per symbol) and
treat what it returns as a convenience copy. Used for securities with no better free source, such as STRC, a
preferred stock whose history only starts in 2025. Each day's values are treated as available one day after
the trading day, which can only delay a feature, never leak one early.
"""

from __future__ import annotations

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart"
DAILY_LAG = pd.Timedelta(days=1)
KEY = ["symbol", EVENT_TIME]


def yahoo_daily(client: HttpClient, symbol: str) -> pd.DataFrame:
    """Daily bars, adjusted close and cash dividends for `symbol`, as far back as Yahoo has them."""
    body = client.get_json(f"{CHART_API}/{symbol}", {"range": "max", "interval": "1d", "events": "div"})
    try:
        result = body["chart"]["result"][0]
        stamps = result["timestamp"]
        quote = result["indicators"]["quote"][0]
        adjusted = result["indicators"]["adjclose"][0]["adjclose"]
    except (KeyError, IndexError, TypeError) as e:
        raise DataError(f"yahoo {symbol}: unexpected response {str(body)[:200]}") from e
    day = utc(pd.to_datetime(stamps, unit="s", utc=True).normalize())
    dividends = {
        int(stamp): float(item["amount"])
        for stamp, item in (result.get("events") or {}).get("dividends", {}).items()
    }
    paid = pd.Series(0.0, index=day)
    for stamp, amount in dividends.items():
        paid[pd.Timestamp(stamp, unit="s", tz="UTC").normalize()] += amount
    frame = pd.DataFrame(
        {
            EVENT_TIME: day,
            AVAILABLE_AT: day + DAILY_LAG,
            "symbol": symbol,
            "open": quote["open"],
            "high": quote["high"],
            "low": quote["low"],
            "close": quote["close"],
            "adjclose": adjusted,
            "volume": quote["volume"],
            "dividend": paid.to_numpy(),
        }
    )
    return frame.dropna(subset=["close", "adjclose"]).reset_index(drop=True)
