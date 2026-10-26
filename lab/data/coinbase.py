"""Coinbase (#1 venue): spot candles and perpetual-futures snapshots.

See docs/research/data-sources.md. Coinbase publishes no historical funding for
its US perpetual, so `perp_snapshot` must be recorded every hour from now on.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

EXCHANGE_API = "https://api.exchange.coinbase.com"
ADVANCED_API = "https://api.coinbase.com/api/v3/brokerage/market"
GRANULARITIES = (60, 300, 900, 3600, 21600, 86400)
MAX_CANDLES = 300
PRICE_COLUMNS = ["open", "high", "low", "close", "volume"]
BTC_PERP = "BIP-20DEC30-CDE"
CANDLE_KEY = ["product", "granularity", EVENT_TIME]
PERP_KEY = ["product", EVENT_TIME]


def _iso(ts: datetime) -> str:
    """A timestamp in the ISO form Coinbase's API expects."""
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class CandleRequest:
    """Which candles to fetch: start <= open time < end."""

    product: str
    granularity: int
    start: datetime
    end: datetime


def _fetch_pages(client: HttpClient, req: CandleRequest) -> list:
    """Candle rows for a request, fetched in windows no larger than the API allows."""
    window = timedelta(seconds=req.granularity * MAX_CANDLES)
    rows: list = []
    cursor = req.start
    while cursor < req.end:
        stop = min(cursor + window, req.end)
        page = client.get_json(
            f"{EXCHANGE_API}/products/{req.product}/candles",
            {"granularity": req.granularity, "start": _iso(cursor), "end": _iso(stop)},
        )
        if not isinstance(page, list):
            raise DataError(f"coinbase candles: unexpected response {str(page)[:200]}")
        rows.extend(page)
        cursor = stop
    return rows


def spot_candles(client: HttpClient, req: CandleRequest, now: datetime) -> pd.DataFrame:
    """Closed candles in the requested range. Bars still open at `now` are dropped."""
    if req.granularity not in GRANULARITIES:
        raise DataError(f"granularity must be one of {GRANULARITIES}, got {req.granularity}")
    if req.start >= req.end:
        raise DataError("start must be before end")
    raw = pd.DataFrame(_fetch_pages(client, req), columns=["time", "low", "high", "open", "close", "volume"])
    times = raw["time"].astype("int64")
    if (times % req.granularity != 0).any():
        raise DataError(f"coinbase candles: bucket times not aligned to {req.granularity}s")

    frame = pd.DataFrame({EVENT_TIME: utc(times, unit="s")})
    frame[AVAILABLE_AT] = frame[EVENT_TIME] + pd.Timedelta(seconds=req.granularity)
    frame["product"] = req.product
    frame["granularity"] = req.granularity
    for col in PRICE_COLUMNS:
        frame[col] = raw[col].astype("float64")
    keep = (
        (frame[EVENT_TIME] >= pd.Timestamp(req.start))
        & (frame[EVENT_TIME] < pd.Timestamp(req.end))
        & (frame[AVAILABLE_AT] <= pd.Timestamp(now))
    )
    return frame[keep].drop_duplicates(subset=[EVENT_TIME]).sort_values(EVENT_TIME).reset_index(drop=True)


def _number(value) -> float:
    """A number from a JSON field, NaN when it is missing or empty."""
    return float(value) if value not in (None, "") else float("nan")


def perp_snapshot(client: HttpClient, now: datetime, product: str = BTC_PERP) -> pd.DataFrame:
    """One observation of the perpetual: price, funding rate, open interest, index."""
    data = client.get_json(f"{ADVANCED_API}/products/{product}")
    details = data.get("future_product_details") if isinstance(data, dict) else None
    if not details:
        raise DataError(f"coinbase {product}: no future_product_details in response")
    observed = utc([now])
    funding_time = details.get("funding_time")
    return pd.DataFrame(
        {
            EVENT_TIME: observed,
            AVAILABLE_AT: observed,
            "product": [product],
            "price": [_number(data.get("price"))],
            "mid_market_price": [_number(data.get("mid_market_price"))],
            "index_price": [_number(details.get("index_price"))],
            "funding_rate": [_number(details.get("funding_rate"))],
            "funding_time": utc([funding_time]),
            "funding_interval": [details.get("funding_interval") or ""],
            "open_interest": [_number(details.get("open_interest"))],
            "contract_size": [_number(details.get("contract_size"))],
        }
    )


INTX_API = "https://api.international.coinbase.com/api/v1"
INTX_PAGE = 500
INTX_KEY = ["instrument", EVENT_TIME]


def _intx_pages(client: HttpClient, instrument: str, since: pd.Timestamp | None) -> list:
    """Funding rows for an INTX instrument, paged newest first until a page reaches `since`."""
    rows: list = []
    offset = 0
    while True:
        page = client.get_json(
            f"{INTX_API}/instruments/{instrument}/funding",
            {"result_limit": INTX_PAGE, "result_offset": offset},
        )
        results = page.get("results") if isinstance(page, dict) else None
        if results is None:
            raise DataError(f"coinbase intx {instrument}: unexpected response {str(page)[:200]}")
        rows.extend(results)
        if len(results) < INTX_PAGE:
            return rows
        if since is not None and utc([results[-1]["event_time"]])[0] <= since:
            return rows
        offset += INTX_PAGE


def intx_funding(
    client: HttpClient, instrument: str = "BTC-PERP", since: datetime | None = None
) -> pd.DataFrame:
    """Hourly funding history of a Coinbase International perpetual (signal only; not US-tradable).

    Pages newest first and stops once it reaches `since`, so refreshes stay cheap.
    """
    cutoff = pd.Timestamp(since) if since is not None else None
    rows = _intx_pages(client, instrument, cutoff)
    settled = utc([r["event_time"] for r in rows])
    frame = pd.DataFrame(
        {
            EVENT_TIME: settled,
            AVAILABLE_AT: settled,
            "instrument": instrument,
            "funding_rate": [float(r["funding_rate"]) for r in rows],
            "mark_price": [_number(r.get("mark_price")) for r in rows],
        }
    )
    if cutoff is not None:
        frame = frame[frame[EVENT_TIME] >= cutoff]
    return frame.sort_values(EVENT_TIME).reset_index(drop=True)
