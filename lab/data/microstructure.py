"""Snapshots that cannot be backfilled: order-book depth, option positioning and forced liquidations.

Three public REST sources, none needing a key, recorded hourly by `lab data record` so that the statistical
power of any future study grows with time:
- Coinbase's level-2 book (the trading venue);
- Deribit's option book summary (open interest, volume and implied volatility by side);
- OKX's recent filled liquidation orders.

Every row carries the time it was observed as both `event_time` and `available_at`, except liquidations,
whose `event_time` is the liquidation itself and whose `available_at` is the observation. Gaps in this record
cannot be repaired later. The liquidation endpoint returns only the most recent orders, so a violent hour can
lose some; rows already stored are never rewritten.
"""

from __future__ import annotations

from datetime import datetime

import numpy as np
import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

BOOK_API = "https://api.exchange.coinbase.com/products/{product}/book"
BOOK_KEY = ["product", EVENT_TIME]
BOOK_BPS = (10, 50, 100)
BOOK_PRODUCTS = ("BTC-USD", "ETH-USD")
DERIBIT_API = "https://www.deribit.com/api/v2/public/get_book_summary_by_currency"
OPTIONS_KEY = ["currency", EVENT_TIME]
DERIBIT_CURRENCIES = ("BTC", "ETH")
OKX_API = "https://www.okx.com/api/v5/public/liquidation-orders"
LIQUIDATION_KEY = ["underlying", EVENT_TIME, "side", "price", "size"]
OKX_UNDERLYINGS = ("BTC-USDT", "ETH-USDT")
OKX_FUNDING_API = "https://www.okx.com/api/v5/public/funding-rate-history"
FUNDING_KEY = ["underlying", EVENT_TIME]


def number(value) -> float:
    """A float, or NaN for a missing or unparseable value."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def levels(body: dict, side: str) -> np.ndarray:
    """The (price, size) rows of one side of a level-2 book."""
    rows = body.get(side) if isinstance(body, dict) else None
    if not rows:
        raise DataError(f"coinbase book: no {side} in response")
    return np.array([[number(r[0]), number(r[1])] for r in rows], dtype=float)


def depth(rows: np.ndarray, keep: np.ndarray) -> float:
    """The dollar value of the selected (price, size) rows."""
    return float((rows[keep, 0] * rows[keep, 1]).sum())


def book_snapshot(client: HttpClient, now: datetime, product: str) -> pd.DataFrame:
    """One observation of the book: spread, dollar depth within 10, 50 and 100 bps of the mid, imbalance."""
    body = client.get_json(BOOK_API.format(product=product), {"level": 2})
    bids, asks = levels(body, "bids"), levels(body, "asks")
    bid, ask = float(bids[:, 0].max()), float(asks[:, 0].min())
    mid = (bid + ask) / 2.0
    observed = utc([now])
    row: dict[str, object] = {
        EVENT_TIME: observed,
        AVAILABLE_AT: observed,
        "product": [product],
        "best_bid": [bid],
        "best_ask": [ask],
        "spread_bps": [(ask - bid) / mid * 1e4],
    }
    depths = {}
    for bps in BOOK_BPS:
        near_bid = depth(bids, bids[:, 0] >= mid * (1 - bps / 1e4))
        near_ask = depth(asks, asks[:, 0] <= mid * (1 + bps / 1e4))
        depths[bps] = (near_bid, near_ask)
        row[f"bid_depth_{bps}bps_usd"] = [near_bid]
        row[f"ask_depth_{bps}bps_usd"] = [near_ask]
    near_bid, near_ask = depths[BOOK_BPS[1]]
    row["imbalance_50bps"] = [ratio(near_bid - near_ask, near_bid + near_ask)]
    return pd.DataFrame(row)


def ratio(top: float, bottom: float) -> float:
    """top / bottom, NaN when the bottom is zero."""
    return top / bottom if bottom else float("nan")


def option_snapshot(client: HttpClient, now: datetime, currency: str) -> pd.DataFrame:
    """One observation of the option market: open interest and 24h volume by side, put/call ratios and the
    open-interest-weighted mark implied volatility."""
    body = client.get_json(DERIBIT_API, {"currency": currency, "kind": "option"})
    result = body.get("result") if isinstance(body, dict) else None
    if not result:
        raise DataError(f"deribit {currency}: no option summaries in response")
    frame = pd.DataFrame(result)
    for column in ("open_interest", "volume", "mark_iv"):
        frame[column] = pd.to_numeric(frame.get(column), errors="coerce")
    put = frame["instrument_name"].str.endswith("-P")
    oi_call, oi_put = (
        float(frame.loc[~put, "open_interest"].sum()),
        float(frame.loc[put, "open_interest"].sum()),
    )
    vol_call, vol_put = float(frame.loc[~put, "volume"].sum()), float(frame.loc[put, "volume"].sum())
    weights = frame["open_interest"].fillna(0.0)
    weighted_iv = float((frame["mark_iv"] * weights).sum() / weights.sum()) if weights.sum() else float("nan")
    observed = utc([now])
    return pd.DataFrame(
        {
            EVENT_TIME: observed,
            AVAILABLE_AT: observed,
            "currency": [currency],
            "instruments": [len(frame)],
            "oi_call": [oi_call],
            "oi_put": [oi_put],
            "put_call_oi": [ratio(oi_put, oi_call)],
            "volume_call": [vol_call],
            "volume_put": [vol_put],
            "put_call_volume": [ratio(vol_put, vol_call)],
            "iv_oi_weighted": [weighted_iv],
        }
    )


def liquidations(client: HttpClient, now: datetime, underlying: str) -> pd.DataFrame:
    """The recent filled liquidation orders of a swap underlying, one row per fill."""
    body = client.get_json(OKX_API, {"instType": "SWAP", "uly": underlying, "state": "filled"})
    if not isinstance(body, dict) or body.get("code") != "0":
        raise DataError(f"okx liquidations {underlying}: unexpected response {str(body)[:200]}")
    rows = [detail for entry in body.get("data") or [] for detail in entry.get("details") or []]
    columns = [EVENT_TIME, AVAILABLE_AT, "underlying", "side", "pos_side", "price", "size", "loss"]
    if not rows:
        return pd.DataFrame({c: [] for c in columns})
    happened = utc([int(r["ts"]) for r in rows], unit="ms")
    observed = pd.DatetimeIndex(utc([now] * len(rows)))
    seen = observed.where(
        observed >= happened, happened
    )  # a fill stamped after our clock (or skew) is seen when it happened
    return pd.DataFrame(
        {
            EVENT_TIME: happened,
            AVAILABLE_AT: seen,
            "underlying": underlying,
            "side": [r.get("side", "") for r in rows],
            "pos_side": [r.get("posSide", "") for r in rows],
            "price": [number(r.get("bkPx")) for r in rows],
            "size": [number(r.get("sz")) for r in rows],
            "loss": [number(r.get("bkLoss")) for r in rows],
        }
    )


def okx_funding(client: HttpClient, now: datetime, underlying: str) -> pd.DataFrame:
    """The most recent settled funding rates of a swap underlying (OKX lists about the last 100 settlements).

    A rate is known when it settles, so `available_at` is the settlement time (never later than our clock).
    """
    body = client.get_json(OKX_FUNDING_API, {"instId": f"{underlying}-SWAP", "limit": 100})
    if not isinstance(body, dict) or body.get("code") != "0":
        raise DataError(f"okx funding {underlying}: unexpected response {str(body)[:200]}")
    rows = body.get("data") or []
    columns = [EVENT_TIME, AVAILABLE_AT, "underlying", "funding_rate", "realized_rate"]
    if not rows:
        return pd.DataFrame({c: [] for c in columns})
    settled = utc([int(r["fundingTime"]) for r in rows], unit="ms")
    seen = pd.DatetimeIndex(utc([now] * len(rows)))
    return pd.DataFrame(
        {
            EVENT_TIME: settled,
            AVAILABLE_AT: seen.where(seen >= settled, settled),
            "underlying": underlying,
            "funding_rate": [number(r.get("fundingRate")) for r in rows],
            "realized_rate": [number(r.get("realizedRate")) for r in rows],
        }
    )
