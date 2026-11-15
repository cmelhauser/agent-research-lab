"""`lab data ...` subcommands: fetch into the point-in-time store and report on it."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from lab.data import binance, coinbase, macro, market, microstructure, yahoo
from lab.data.http import HttpClient
from lab.data.store import Store
from lab.errors import DataError
from lab.exit_codes import EXIT_ERROR, EXIT_OK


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
    """A command-line time as a UTC timestamp."""
    try:
        ts = pd.Timestamp(text)
    except ValueError as e:
        raise DataError(f"invalid timestamp {text!r}") from e
    return (ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")).to_pydatetime()


def _save(store: Store, dataset: str, frame: pd.DataFrame, key: list[str]) -> int:
    """Write a frame into the store and return how many new rows it added."""
    added = store.write(dataset, frame, key) if len(frame) else 0
    print(f"{dataset}: fetched {len(frame)} rows, {added} new")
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
    return _save(store_for(root, args), dataset, frame, coinbase.CANDLE_KEY)


def cmd_coinbase_perp(root: Path, args: argparse.Namespace) -> int:
    """Record one perpetual-futures snapshot (run hourly)."""
    frame = coinbase.perp_snapshot(make_client(), now(), args.product)
    return _save(store_for(root, args), f"coinbase/perp/{args.product}", frame, coinbase.PERP_KEY)


def cmd_coinbase_intx_funding(root: Path, args: argparse.Namespace) -> int:
    """Fetch Coinbase International funding history, incrementally after the first run."""
    store = store_for(root, args)
    dataset = f"coinbase/intx_funding/{args.instrument}"
    last = store.manifest().get(dataset, {}).get("last_event")
    since = None if args.full or last is None else _timestamp(last)
    frame = coinbase.intx_funding(make_client(), args.instrument, since)
    return _save(store, dataset, frame, coinbase.INTX_KEY)


def _binance_fetch(root: Path, args: argparse.Namespace, kind: str) -> int:
    """Fetch Binance archive klines, funding or metrics for the requested months and store them."""
    client, store = make_client(), store_for(root, args)
    if kind == "metrics":
        periods, dataset = binance.days(args.first, args.last), f"binance/um/metrics/{args.symbol}"
    elif kind == "klines":
        periods = binance.months(args.first, args.last)
        dataset = f"binance/{args.market}/klines/{args.symbol}/{args.interval}"
    else:
        periods, dataset = binance.months(args.first, args.last), f"binance/um/funding/{args.symbol}"
    fetched = added = 0
    for period in periods:
        if kind == "klines":
            path = binance.archive_path(args.market, "klines", args.symbol, period, args.interval)
            raw = binance.read_csv(binance.download(client, path), binance.KLINE_COLUMNS)
            frame, key = binance.parse_klines(raw, args.symbol, args.market, args.interval), binance.KLINE_KEY
        elif kind == "metrics":
            path = binance.archive_path("um", "metrics", args.symbol, period)
            frame = binance.parse_metrics(binance.read_csv(binance.download(client, path)), args.symbol)
            key = binance.METRICS_KEY
        else:
            path = binance.archive_path("um", "fundingRate", args.symbol, period)
            frame = binance.parse_funding(binance.read_csv(binance.download(client, path)), args.symbol)
            key = binance.FUNDING_KEY
        fetched += len(frame)
        added += store.write(dataset, frame, key)
    print(f"{dataset}: fetched {fetched} rows, {added} new")
    return EXIT_OK


def cmd_binance_klines(root: Path, args: argparse.Namespace) -> int:
    """Fetch monthly kline archives."""
    return _binance_fetch(root, args, "klines")


def cmd_binance_funding(root: Path, args: argparse.Namespace) -> int:
    """Fetch monthly USD-M funding-rate archives."""
    return _binance_fetch(root, args, "funding")


def cmd_binance_metrics(root: Path, args: argparse.Namespace) -> int:
    """Fetch daily USD-M open interest and long/short archives."""
    return _binance_fetch(root, args, "metrics")


def cmd_defillama_stablecoins(root: Path, args: argparse.Namespace) -> int:
    """Fetch total stablecoin supply history."""
    frame = market.stablecoin_supply(make_client())
    return _save(store_for(root, args), "defillama/stablecoins/total", frame, market.STABLECOIN_KEY)


def cmd_defillama_usdc(root: Path, args: argparse.Namespace) -> int:
    """Fetch USDC supply history."""
    frame = market.stablecoin_supply(make_client(), market.USDC_ID)
    return _save(store_for(root, args), "defillama/stablecoins/usdc", frame, market.STABLECOIN_KEY)


def cmd_coinmetrics_mcap(root: Path, args: argparse.Namespace) -> int:
    """Fetch daily market caps."""
    frame = market.market_caps(make_client(), args.assets.split(","), args.start)
    return _save(store_for(root, args), "coinmetrics/market_cap", frame, market.MARKET_CAP_KEY)


def cmd_coinmetrics_onchain(root: Path, args: argparse.Namespace) -> int:
    """Fetch daily BTC on-chain metrics."""
    frame = market.onchain_metrics(make_client(), args.start)
    return _save(store_for(root, args), "coinmetrics/onchain/btc", frame, market.ONCHAIN_KEY)


def cmd_coingecko_global(root: Path, args: argparse.Namespace) -> int:
    """Record one global-market snapshot (run hourly)."""
    frame = market.coingecko_global(make_client(), now())
    return _save(store_for(root, args), "coingecko/global", frame, market.GLOBAL_KEY)


def cmd_yahoo_daily(root: Path, args: argparse.Namespace) -> int:
    """Fetch a stock's daily prices and dividends from Yahoo Finance's public chart endpoint."""
    frame = yahoo.yahoo_daily(make_client(), args.symbol, now())
    return _save(store_for(root, args), f"yahoo/daily/{args.symbol}", frame, yahoo.KEY)


def cmd_fred(root: Path, args: argparse.Namespace) -> int:
    """Fetch first-release FRED observations."""
    client, store, key = make_client(), store_for(root, args), os.environ.get("FRED_API_KEY", "")
    for series in args.series or macro.DEFAULT_SERIES:
        _save(store, f"fred/{series}", macro.fred_series(client, series, key, args.start), macro.FRED_KEY)
    return EXIT_OK


class Recording(NamedTuple):
    """A snapshot source: what it is recorded for, how it is fetched and where it is stored."""

    items: tuple[str, ...]
    fetch: Callable
    dataset: str
    key: list[str]


BOOKS = Recording(
    microstructure.BOOK_PRODUCTS, microstructure.book_snapshot, "coinbase/book/{}", microstructure.BOOK_KEY
)
OPTIONS = Recording(
    microstructure.DERIBIT_CURRENCIES,
    microstructure.option_snapshot,
    "deribit/options/{}",
    microstructure.OPTIONS_KEY,
)
LIQUIDATIONS = Recording(
    microstructure.OKX_UNDERLYINGS,
    microstructure.liquidations,
    "okx/liquidations/{}",
    microstructure.LIQUIDATION_KEY,
)
FUNDING = Recording(
    microstructure.OKX_UNDERLYINGS,
    microstructure.okx_funding,
    "okx/funding/{}",
    microstructure.FUNDING_KEY,
)


def _record_each(root: Path, args: argparse.Namespace, source: Recording) -> int:
    """Record one snapshot per item (a product, currency or underlying); every item is tried, then any
    failure is raised together so one bad endpoint does not hide the others."""
    store, client, stamp = store_for(root, args), make_client(), now()
    errors = []
    for item in source.items:
        try:
            _save(store, source.dataset.format(item), source.fetch(client, stamp, item), source.key)
        except Exception as e:  # pylint: disable=broad-exception-caught
            errors.append(f"{item}: {e!r}")  # any failure, so one bad endpoint never hides the other items
    if errors:
        raise DataError("; ".join(errors))
    return EXIT_OK


def cmd_coinbase_book(root: Path, args: argparse.Namespace) -> int:
    """Record order-book depth snapshots for BTC-USD and ETH-USD (run hourly)."""
    return _record_each(root, args, BOOKS)


def cmd_deribit_options(root: Path, args: argparse.Namespace) -> int:
    """Record option-market summaries for BTC and ETH (run hourly)."""
    return _record_each(root, args, OPTIONS)


def cmd_okx_liquidations(root: Path, args: argparse.Namespace) -> int:
    """Record the recent filled liquidation orders of BTC and ETH swaps (run hourly)."""
    return _record_each(root, args, LIQUIDATIONS)


def cmd_okx_funding(root: Path, args: argparse.Namespace) -> int:
    """Record the recent settled funding rates of BTC and ETH swaps (run hourly; backs up Coinbase INTX)."""
    return _record_each(root, args, FUNDING)


RECORDERS = (
    cmd_coinbase_perp,
    cmd_coingecko_global,
    cmd_coinbase_book,
    cmd_deribit_options,
    cmd_okx_liquidations,
    cmd_okx_funding,
)


def cmd_record(root: Path, args: argparse.Namespace) -> int:
    """Run every snapshot recorder once. A failure in one doesn't stop the others."""
    failed = 0
    for recorder in RECORDERS:
        try:
            recorder(root, args)
        except Exception as e:  # pylint: disable=broad-exception-caught
            failed += 1  # any failure: the later recorders still run, the loss-sensitive ones come last
            print(f"error: {recorder.__name__}: {e!r}", file=sys.stderr)
    return EXIT_ERROR if failed else EXIT_OK


def _add(cmds, name: str, func, help_text: str) -> argparse.ArgumentParser:
    """Add one `lab data` sub-command and return its parser."""
    p = cmds.add_parser(name, help=help_text)
    p.set_defaults(func=func)
    return p


def register(sub: argparse._SubParsersAction) -> None:
    """Add `lab data ...` to the main parser."""
    data = sub.add_parser("data", help="fetch market data into the point-in-time store")
    data.add_argument("--data-dir", help="store location (default: $LAB_DATA_DIR or <root>/data)")
    cmds = data.add_subparsers(dest="action", required=True)

    _add(cmds, "status", cmd_status, "datasets, row counts, and hashes")
    _add(cmds, "coinbase-book", cmd_coinbase_book, "Coinbase order-book depth snapshot (no history)")
    _add(cmds, "deribit-options", cmd_deribit_options, "Deribit option open interest, volume and IV snapshot")
    _add(cmds, "okx-liquidations", cmd_okx_liquidations, "OKX recent filled liquidation orders")
    _add(cmds, "okx-funding", cmd_okx_funding, "OKX recent settled funding rates (BTC and ETH swaps)")
    p = _add(
        cmds,
        "record",
        cmd_record,
        "record hourly snapshots (Coinbase perp, CoinGecko global, books, options, liquidations, funding)",
    )
    p.set_defaults(product=coinbase.BTC_PERP)

    p = _add(cmds, "coinbase-candles", cmd_coinbase_candles, "Coinbase spot candles")
    p.add_argument("product", help="e.g. BTC-USD")
    p.add_argument("--granularity", type=int, default=3600, choices=coinbase.GRANULARITIES)
    p.add_argument("--start", required=True, help="UTC start, e.g. 2024-01-01")
    p.add_argument("--end", help="UTC end (default: now)")
    p = _add(cmds, "coinbase-perp", cmd_coinbase_perp, "record a perpetual snapshot (run hourly)")
    p.add_argument("--product", default=coinbase.BTC_PERP)
    p = _add(cmds, "coinbase-intx-funding", cmd_coinbase_intx_funding, "Coinbase International funding")
    p.add_argument("--instrument", default="BTC-PERP")
    p.add_argument("--full", action="store_true", help="refetch all history, not just new rows")

    for name, func, help_text in (
        ("binance-klines", cmd_binance_klines, "Binance archive candles (monthly files)"),
        ("binance-funding", cmd_binance_funding, "Binance USD-M funding rates (monthly files)"),
        ("binance-metrics", cmd_binance_metrics, "Binance USD-M open interest, long/short (daily files)"),
    ):
        p = _add(cmds, name, func, help_text)
        p.add_argument("symbol", help="e.g. BTCUSDT")
        unit = "YYYY-MM-DD" if name == "binance-metrics" else "YYYY-MM"
        p.add_argument("--from", dest="first", required=True, help=f"first period, {unit}")
        p.add_argument("--to", dest="last", required=True, help=f"last period, {unit}")
        if name == "binance-klines":
            p.add_argument("--market", choices=sorted(binance.MARKETS), default="spot")
            p.add_argument("--interval", default="1h", help="e.g. 1m, 15m, 1h, 4h, 1d")

    _add(cmds, "defillama-stablecoins", cmd_defillama_stablecoins, "total stablecoin supply (daily)")
    _add(cmds, "defillama-usdc", cmd_defillama_usdc, "USDC supply (daily)")
    p = _add(cmds, "coinmetrics-mcap", cmd_coinmetrics_mcap, "daily market caps (CoinMetrics community)")
    p.add_argument("--assets", default="btc,eth")
    p.add_argument("--start", default="2015-01-01")
    p = _add(cmds, "coinmetrics-onchain", cmd_coinmetrics_onchain, "daily BTC on-chain metrics (CoinMetrics)")
    p.add_argument("--start", default="2015-01-01")
    _add(cmds, "coingecko-global", cmd_coingecko_global, "record a global-market snapshot (run hourly)")
    p = _add(cmds, "yahoo-daily", cmd_yahoo_daily, "a stock's daily prices and dividends (Yahoo, unofficial)")
    p.add_argument("symbol", help="e.g. STRC")
    p = _add(cmds, "fred", cmd_fred, "FRED macro series, first releases (needs FRED_API_KEY)")
    p.add_argument("series", nargs="*", help=f"series IDs (default: {' '.join(macro.DEFAULT_SERIES)})")
    p.add_argument("--start", default="2010-01-01")
