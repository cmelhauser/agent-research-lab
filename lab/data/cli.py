"""`lab data ...` subcommands: fetch into the point-in-time store and report on it."""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from lab.data import binance, coinbase
from lab.data.http import HttpClient
from lab.data.store import Store
from lab.errors import DataError

EXIT_OK = 0


def now() -> datetime:
    """Current UTC time (patched in tests)."""
    return datetime.now(UTC)


def make_client() -> HttpClient:
    """HTTP client used by every fetch (patched in tests)."""
    return HttpClient(min_interval_s=0.15)


def store_for(root: Path, args: argparse.Namespace) -> Store:
    """--data-dir, else $LAB_DATA_DIR, else <root>/data."""
    return Store(Path(args.data_dir or os.environ.get("LAB_DATA_DIR") or root / "data"))


def _timestamp(text: str) -> datetime:
    try:
        ts = pd.Timestamp(text)
    except ValueError as e:
        raise DataError(f"invalid timestamp {text!r}") from e
    return (ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")).to_pydatetime()


def _report(dataset: str, fetched: int, added: int) -> int:
    print(f"{dataset}: fetched {fetched} rows, {added} new")
    return EXIT_OK


def cmd_status(root: Path, args: argparse.Namespace) -> int:
    """Print the store manifest."""
    print(json.dumps(store_for(root, args).manifest(), indent=2, sort_keys=True))
    return EXIT_OK


def cmd_coinbase_candles(root: Path, args: argparse.Namespace) -> int:
    """Fetch closed spot candles."""
    end = _timestamp(args.end) if args.end else now()
    request = coinbase.CandleRequest(args.product, args.granularity, _timestamp(args.start), end)
    frame = coinbase.spot_candles(make_client(), request, now())
    dataset = f"coinbase/candles/{args.product}/{args.granularity}"
    return _report(dataset, len(frame), store_for(root, args).write(dataset, frame, coinbase.CANDLE_KEY))


def cmd_coinbase_perp(root: Path, args: argparse.Namespace) -> int:
    """Record one perpetual-futures snapshot (run hourly)."""
    frame = coinbase.perp_snapshot(make_client(), now(), args.product)
    dataset = f"coinbase/perp/{args.product}"
    return _report(dataset, len(frame), store_for(root, args).write(dataset, frame, coinbase.PERP_KEY))


def _binance_months(root: Path, args: argparse.Namespace, dataset_kind: str) -> int:
    client, store = make_client(), store_for(root, args)
    fetched = added = 0
    if dataset_kind == "klines":
        dataset = f"binance/{args.market}/klines/{args.symbol}/{args.interval}"
    else:
        dataset = f"binance/um/funding/{args.symbol}"
    for month in binance.months(args.first, args.last):
        if dataset_kind == "klines":
            path = binance.archive_path(args.market, "klines", args.symbol, month, args.interval)
            raw = binance.read_csv(binance.download(client, path), binance.KLINE_COLUMNS)
            frame = binance.parse_klines(raw, args.symbol, args.market, args.interval)
            key = binance.KLINE_KEY
        else:
            path = binance.archive_path("um", "fundingRate", args.symbol, month)
            frame = binance.parse_funding(binance.read_csv(binance.download(client, path)), args.symbol)
            key = binance.FUNDING_KEY
        fetched += len(frame)
        added += store.write(dataset, frame, key)
    return _report(dataset, fetched, added)


def cmd_binance_klines(root: Path, args: argparse.Namespace) -> int:
    """Fetch monthly kline archives."""
    return _binance_months(root, args, "klines")


def cmd_binance_funding(root: Path, args: argparse.Namespace) -> int:
    """Fetch monthly USD-M funding-rate archives."""
    return _binance_months(root, args, "funding")


def register(sub: argparse._SubParsersAction) -> None:
    """Add `lab data ...` to the main parser."""
    data = sub.add_parser("data", help="fetch market data into the point-in-time store")
    data.add_argument("--data-dir", help="store location (default: $LAB_DATA_DIR or <root>/data)")
    cmds = data.add_subparsers(dest="action", required=True)

    cmds.add_parser("status", help="datasets, row counts, and hashes").set_defaults(func=cmd_status)

    p = cmds.add_parser("coinbase-candles", help="Coinbase spot candles")
    p.set_defaults(func=cmd_coinbase_candles)
    p.add_argument("product", help="e.g. BTC-USD")
    p.add_argument("--granularity", type=int, default=3600, choices=coinbase.GRANULARITIES)
    p.add_argument("--start", required=True, help="UTC start, e.g. 2024-01-01")
    p.add_argument("--end", help="UTC end (default: now)")

    p = cmds.add_parser("coinbase-perp", help="record a perpetual snapshot (run hourly)")
    p.set_defaults(func=cmd_coinbase_perp)
    p.add_argument("--product", default=coinbase.BTC_PERP)

    for name, func, help_text in (
        ("binance-klines", cmd_binance_klines, "Binance archive candles"),
        ("binance-funding", cmd_binance_funding, "Binance USD-M funding rates"),
    ):
        p = cmds.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        p.add_argument("symbol", help="e.g. BTCUSDT")
        p.add_argument("--from", dest="first", required=True, help="first month, YYYY-MM")
        p.add_argument("--to", dest="last", required=True, help="last month, YYYY-MM")
        if name == "binance-klines":
            p.add_argument("--market", choices=sorted(binance.MARKETS), default="spot")
            p.add_argument("--interval", default="1h", help="e.g. 1m, 15m, 1h, 4h, 1d")
