"""Crypto-wide context: stablecoin supply, market caps, and a global snapshot.

Free sources have no full history of BTC dominance or total market cap
(docs/research/data-sources.md). Backtests use a proxy built from CoinMetrics
market caps and DefiLlama stablecoin supply; `coingecko_global` records the
real figures from now on.

Daily values are treated as available one day after their timestamp. That is
conservative: it can only delay a feature, never leak one early.
"""

from __future__ import annotations

from datetime import datetime

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

DEFILLAMA_API = "https://stablecoins.llama.fi"
COINMETRICS_API = "https://community-api.coinmetrics.io/v4"
COINGECKO_API = "https://api.coingecko.com/api/v3"
DAILY_LAG = pd.Timedelta(days=1)
STABLECOIN_KEY = [EVENT_TIME]
MARKET_CAP_KEY = ["asset", EVENT_TIME]
ONCHAIN_KEY = [EVENT_TIME]
ONCHAIN_LAG = pd.Timedelta(days=2)
ONCHAIN_METRICS = {
    "AdrActCnt": "active_addresses",
    "CapMVRVCur": "mvrv",
    "FeeTotNtv": "fees_btc",
    "FlowInExNtv": "exchange_inflow",
    "FlowOutExNtv": "exchange_outflow",
    "HashRate": "hash_rate",
    "SplyExNtv": "exchange_supply",
    "TxCnt": "transactions",
}
GLOBAL_KEY = [EVENT_TIME]


USDC_ID = "2"  # DefiLlama's id for USD Coin


def stablecoin_supply(client: HttpClient, coin: str | None = None) -> pd.DataFrame:
    """Stablecoin supply in USD per day: every peg summed, or one coin by its DefiLlama id."""
    data = client.get_json(f"{DEFILLAMA_API}/stablecoincharts/all", {"stablecoin": coin} if coin else None)
    if not isinstance(data, list):
        raise DataError(f"defillama: unexpected response {str(data)[:200]}")
    event = utc([int(row["date"]) for row in data], unit="s")
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + DAILY_LAG,
            "supply_usd": [float(sum((row.get("totalCirculatingUSD") or {}).values())) for row in data],
        }
    )


def _coinmetrics_rows(client: HttpClient, assets: list[str], metrics: list[str], start: str) -> list[dict]:
    """Every daily row for `assets` and `metrics`, following the API's page links."""
    url: str | None = f"{COINMETRICS_API}/timeseries/asset-metrics"
    params: dict | None = {
        "assets": ",".join(assets),
        "metrics": ",".join(metrics),
        "frequency": "1d",
        "start_time": start,
        "paging_from": "start",
        "page_size": 10000,
    }
    rows: list = []
    while url:
        page = client.get_json(url, params)
        if not isinstance(page, dict) or "data" not in page:
            raise DataError(f"coinmetrics: unexpected response {str(page)[:200]}")
        rows.extend(page["data"])
        url, params = page.get("next_page_url"), None  # the next-page URL carries its own query
    return rows


def market_caps(client: HttpClient, assets: list[str], start: str) -> pd.DataFrame:
    """Daily market cap in USD per asset (CoinMetrics community API, no key)."""
    rows = [r for r in _coinmetrics_rows(client, assets, ["CapMrktCurUSD"], start) if r.get("CapMrktCurUSD")]
    event = utc([r["time"] for r in rows])
    return pd.DataFrame(
        {
            EVENT_TIME: event,
            AVAILABLE_AT: event + DAILY_LAG,
            "asset": [r["asset"] for r in rows],
            "market_cap_usd": [float(r["CapMrktCurUSD"]) for r in rows],
        }
    )


def onchain_metrics(client: HttpClient, start: str) -> pd.DataFrame:
    """Daily BTC on-chain metrics (CoinMetrics community API, no key), one column per metric.

    On-chain data is reconstructed and sometimes revised after the fact, and this store keeps the
    first value fetched, not the first value the provider published. To soften that, each day is
    treated as available `ONCHAIN_LAG` after it ends (one day later than prices).
    """
    rows = _coinmetrics_rows(client, ["btc"], list(ONCHAIN_METRICS), start)
    event = utc([r["time"] for r in rows])
    frame = pd.DataFrame({EVENT_TIME: event, AVAILABLE_AT: event + ONCHAIN_LAG})
    for metric, column in ONCHAIN_METRICS.items():
        frame[column] = pd.to_numeric(pd.Series([r.get(metric) for r in rows]), errors="coerce")
    return frame.dropna(subset=list(ONCHAIN_METRICS.values()), how="all").reset_index(drop=True)


def coingecko_global(client: HttpClient, now: datetime) -> pd.DataFrame:
    """One snapshot of total market cap, volume, and BTC/ETH dominance (record hourly)."""
    body = client.get_json(f"{COINGECKO_API}/global")
    data = body.get("data") if isinstance(body, dict) else None
    if not data:
        raise DataError(f"coingecko: unexpected response {str(body)[:200]}")
    observed = utc([now])
    shares = data.get("market_cap_percentage") or {}
    return pd.DataFrame(
        {
            EVENT_TIME: observed,
            AVAILABLE_AT: observed,
            "total_market_cap_usd": [float(data["total_market_cap"]["usd"])],
            "total_volume_usd": [float(data["total_volume"]["usd"])],
            "btc_dominance_pct": [float(shares.get("btc", "nan"))],
            "eth_dominance_pct": [float(shares.get("eth", "nan"))],
            "source_updated_at": utc([data.get("updated_at")], unit="s"),
        }
    )
