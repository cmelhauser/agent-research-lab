"""What a builder may use while developing a trading agent: development data only.

Builders load bars through `dev_bars`, never from `data/` directly, so the
validation and holdout periods stay out of reach. The eval suite scores the
same strategy function on validation data it controls itself.
"""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd

from lab.backtest.engine import Costs, Strategy, backtest, fold_win_share
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import Store
from lab.errors import LabError
from lab.research import timeframe
from lab.research.split import development, training

ROOT = Path(__file__).resolve().parents[2]
FOLDS = 4
INTRADAY_INTERVALS = ("5m", "15m", "1h")
INTRADAY_SYMBOLS = ("BTCUSDT", "ETHUSDT", "XRPUSDT", "SOLUSDT")


def data_dir() -> Path:
    """$LAB_DATA_DIR, else <repo>/data."""
    return Path(os.environ.get("LAB_DATA_DIR") or ROOT / "data")


def dev_bars(tf: str = "4h", store: Store | None = None) -> pd.DataFrame:
    """Bars fully known before the validation period starts."""
    return development(timeframe.load_bars(store or Store(data_dir()), tf))


def dev_intraday(symbol: str = "BTCUSDT", interval: str = "1h", store: Store | None = None) -> pd.DataFrame:
    """Binance spot bars of one coin at 5-minute, 15-minute or hourly resolution, as far back as the archive
    goes (BTC and ETH from 2017-08, XRP from 2018-05, SOL from 2020-08), cut at the validation start like
    `dev_bars`. Run `scripts/backfill.sh` and `scripts/backfill-intraday.sh` to fill the store."""
    if symbol not in INTRADAY_SYMBOLS or interval not in INTRADAY_INTERVALS:
        raise LabError(f"choose a symbol from {INTRADAY_SYMBOLS} and an interval from {INTRADAY_INTERVALS}")
    return development((store or Store(data_dir())).read(f"binance/spot/klines/{symbol}/{interval}"))


def training_bars(tf: str = "4h", store: Store | None = None) -> pd.DataFrame:
    """Development plus validation bars. Used by the eval suite, not by builders."""
    return training(timeframe.load_bars(store or Store(data_dir()), tf))


def dev_report(strategy: Strategy, costs: Costs | None = None, tf: str = "4h") -> dict[str, float]:
    """Backtest `strategy` on development data: a free, uncounted way to iterate."""
    bars = dev_bars(tf)
    result = backtest(bars, strategy(bars), costs or Costs())
    held = backtest(bars, pd.Series(1.0, index=bars.index), Costs(0.0, 0.0))
    per_year = pd.Timedelta(days=365) / bars["event_time"].diff().median()
    return {
        "sharpe_annual": annualized_sharpe(result.returns, per_year),
        "max_drawdown": max_drawdown(result.returns),
        "trades": float(result.trades),
        "fold_win_share": fold_win_share(result.returns, held.returns, FOLDS),
        "exposure": result.exposure,
    }
