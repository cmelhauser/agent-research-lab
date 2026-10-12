"""Binance (#2 venue): the public data.binance.vision archive, verified by checksum.

Signal source only (Binance.com trading is unavailable from the US). Archive
quirks handled here (see docs/research/data-sources.md):
  - spot CSVs have no header row; futures CSVs mostly do
  - spot timestamps switched from milliseconds to microseconds in 2025-01
"""

from __future__ import annotations

import hashlib
import io
import re
import zipfile

import pandas as pd

from lab.data.http import HttpClient
from lab.data.store import AVAILABLE_AT, EVENT_TIME, utc
from lab.errors import DataError

ARCHIVE = "https://data.binance.vision/data"
MARKETS = {"spot": "spot", "um": "futures/um"}
KLINE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "trades",
    "taker_buy_volume",
    "taker_buy_quote_volume",
    "ignore",
]
KLINE_KEY = ["symbol", "market", "interval", EVENT_TIME]
FUNDING_KEY = ["symbol", EVENT_TIME]
PERIOD = re.compile(r"^\d{4}-\d{2}(-\d{2})?$")
MICROSECONDS_FROM = 10**14  # epoch values this large are µs, not ms


def archive_path(market: str, dataset: str, symbol: str, period: str, interval: str | None = None) -> str:
    """Path under ARCHIVE for a monthly ("2024-01") or daily ("2024-01-31") file."""
    if market not in MARKETS:
        raise DataError(f"market must be one of {sorted(MARKETS)}")
    if not PERIOD.match(period):
        raise DataError(f"period must be YYYY-MM or YYYY-MM-DD, got {period!r}")
    freq = "monthly" if len(period) == 7 else "daily"
    base = f"{MARKETS[market]}/{freq}/{dataset}/{symbol}"
    if dataset == "klines":
        if not interval:
            raise DataError("klines need an interval, e.g. 1h")
        return f"{base}/{interval}/{symbol}-{interval}-{period}.zip"
    return f"{base}/{symbol}-{dataset}-{period}.zip"


def download(client: HttpClient, path: str) -> bytes:
    """Fetch an archive file and verify it against its published SHA-256."""
    body = client.get(f"{ARCHIVE}/{path}")
    published = client.get(f"{ARCHIVE}/{path}.CHECKSUM").decode().split()
    actual = hashlib.sha256(body).hexdigest()
    if not published or published[0] != actual:
        raise DataError(f"{path}: checksum mismatch (published {published[:1]}, got {actual})")
    return body


def read_csv(archive: bytes, columns: list[str] | None = None) -> pd.DataFrame:
    """The single CSV inside an archive, with any header row skipped.

    If `columns` is given it names the columns by position, because header
    spellings vary between markets (futures say "count" where we say
    "trades"). Otherwise the file's own header is used.
    """
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        names = zf.namelist()
        if len(names) != 1:
            raise DataError(f"expected one file in archive, found {names}")
        text = zf.read(names[0]).decode()
    first_field = text.split(",", 1)[0].strip()
    has_header = not first_field.lstrip("-").replace(".", "", 1).isdigit()
    if columns is None:
        if not has_header:
            raise DataError("archive has no header row and no column names were given")
        return pd.read_csv(io.StringIO(text))
    frame = pd.read_csv(io.StringIO(text), header=0 if has_header else None)
    if len(frame.columns) != len(columns):
        raise DataError(f"expected {len(columns)} columns, archive has {len(frame.columns)}")
    frame.columns = columns
    return frame


def epoch_to_utc(values: pd.Series) -> pd.Series:
    """Epoch timestamps in ms or µs (detected per value) to UTC."""
    raw = values.astype("int64")
    micros = raw.where(raw >= MICROSECONDS_FROM, raw * 1000)
    return utc(micros, unit="us")


def parse_klines(raw: pd.DataFrame, symbol: str, market: str, interval: str) -> pd.DataFrame:
    """Candles; available once the bar closes (open time + interval)."""
    event = epoch_to_utc(raw["open_time"])
    frame = pd.DataFrame({EVENT_TIME: event, AVAILABLE_AT: event + pd.Timedelta(interval)})
    frame["symbol"] = symbol
    frame["market"] = market
    frame["interval"] = interval
    for col in ("open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"):
        frame[col] = raw[col].astype("float64")
    frame["trades"] = raw["trades"].astype("int64")
    return frame


def parse_funding(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """Settled funding rates; known at settlement (calc_time)."""
    settled = epoch_to_utc(raw["calc_time"])
    return pd.DataFrame(
        {
            EVENT_TIME: settled,
            AVAILABLE_AT: settled,
            "symbol": symbol,
            "funding_rate": raw["last_funding_rate"].astype("float64"),
            "interval_hours": raw["funding_interval_hours"].astype("int64"),
        }
    )


def months(first: str, last: str) -> list[str]:
    """Inclusive list of YYYY-MM between two months."""
    try:
        periods = pd.period_range(first, last, freq="M")
    except ValueError as e:
        raise DataError(f"invalid month range {first}..{last}") from e
    if periods.empty:
        raise DataError(f"empty month range {first}..{last}")
    return [str(p) for p in periods]


def days(first: str, last: str) -> list[str]:
    """Inclusive list of YYYY-MM-DD between two days."""
    try:
        periods = pd.date_range(first, last, freq="D")
    except ValueError as e:
        raise DataError(f"invalid day range {first}..{last}") from e
    if periods.empty:
        raise DataError(f"empty day range {first}..{last}")
    return [p.strftime("%Y-%m-%d") for p in periods]


METRICS_KEY = ["symbol", EVENT_TIME]
METRICS_COLUMNS = {
    "sum_open_interest": "open_interest",
    "sum_open_interest_value": "open_interest_usd",
    "count_toptrader_long_short_ratio": "top_trader_account_ratio",
    "sum_toptrader_long_short_ratio": "top_trader_position_ratio",
    "count_long_short_ratio": "account_long_short_ratio",
    "sum_taker_long_short_vol_ratio": "taker_buy_sell_ratio",
}
METRICS_LAG = pd.Timedelta(minutes=5)


def parse_metrics(raw: pd.DataFrame, symbol: str) -> pd.DataFrame:
    """5-minute open interest and long/short ratios (daily archive files only).

    create_time labels each 5-minute snapshot; it's treated as available one
    snapshot later, which is conservative.
    """
    event = utc(raw["create_time"])
    frame = pd.DataFrame({EVENT_TIME: event, AVAILABLE_AT: event + METRICS_LAG, "symbol": symbol})
    for source, name in METRICS_COLUMNS.items():
        frame[name] = raw[source].astype("float64")
    return frame
