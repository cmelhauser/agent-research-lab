"""Daily stock prices and dividends from Yahoo Finance's public chart endpoint.

This endpoint is unofficial and has no published terms or SLA, so use it gently (one request per symbol) and
treat what it returns as a convenience copy. Used for securities with no better free source, such as STRC, a
preferred stock whose history only starts in 2025. Each day's values are treated as available one day after
the trading day, which can only delay a feature, never leak one early.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

CHART_API = "https://query1.finance.yahoo.com/v8/finance/chart"
DAILY_LAG = pd.Timedelta(days=1)
DAY_SECONDS = 86_400
KEY = ["symbol", EVENT_TIME]
FIRST_DAY = int(pd.Timestamp("2003-01-01", tz="UTC").timestamp())


def dividends_on(day: pd.Series, result: dict) -> list[float]:
    """Cash dividends per share on each of the given days (zero on days without one)."""
    paid = pd.Series(0.0, index=day)
    events = (result.get("events") or {}).get("dividends", {})
    for stamp, item in events.items():
        ex_date = pd.Timestamp(int(stamp), unit="s", tz="UTC").normalize()
        if ex_date in paid.index:  # an event dated past the last bar is picked up by a later fetch
            paid[ex_date] += float(item["amount"])
    return paid.to_numpy().tolist()


def total_return(frame: pd.DataFrame) -> pd.Series:
    """A total-return price level (dividends reinvested) built from raw closes and dividends, by event time.

    Yahoo's `adjclose` is rescaled backwards by every later dividend, and the store keeps the first value it
    saw for each day, so a stored `adjclose` mixes bases and loses dividends that arrive after the first
    fetch. Raw closes and cash dividends are final once printed, so the level is built from them.
    """
    ordered = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    close, dividend = ordered["close"].astype(float), ordered["dividend"].astype(float)
    growth = ((close + dividend) / close.shift(1)).fillna(1.0)
    return pd.Series(close.iloc[0] * growth.cumprod().to_numpy(), index=pd.DatetimeIndex(ordered[EVENT_TIME]))


def yahoo_daily(client: HttpClient, symbol: str, now: datetime | None = None) -> pd.DataFrame:
    """Daily bars, adjusted close and cash dividends for `symbol` from 2003 to `now`.

    An explicit period is used because `range=max` quietly returns monthly bars for long histories.
    """
    moment = now or datetime.now(UTC)
    until = int(moment.timestamp()) + DAY_SECONDS
    body = client.get_json(
        f"{CHART_API}/{symbol}",
        {"period1": FIRST_DAY, "period2": until, "interval": "1d", "events": "div"},
    )
    try:
        result = body["chart"]["result"][0]
        day = utc(pd.to_datetime(result["timestamp"], unit="s", utc=True).normalize())
        quote, adjusted = result["indicators"]["quote"][0], result["indicators"]["adjclose"][0]["adjclose"]
    except (KeyError, IndexError, TypeError) as e:
        raise DataError(f"yahoo {symbol}: unexpected response {str(body)[:200]}") from e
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
            "dividend": dividends_on(day, result),
        }
    )
    closed = frame[
        frame[AVAILABLE_AT] <= pd.Timestamp(moment)
    ]  # today's bar is still open: it is not a close yet
    return closed.dropna(subset=["close", "adjclose"]).reset_index(drop=True)
