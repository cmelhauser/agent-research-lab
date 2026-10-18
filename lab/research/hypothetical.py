"""A hypothetical estimate for the four paper accounts held together, 25% each.

Descriptive, not a decision: it mixes the backtests of the incumbent, the shadow candidate, `dollar-weak`
and the three ETF sleeves (equal-weight average, rebalanced daily) and shows how that mix behaved in the
research period and in 2025-26, next to passive buy and hold, plus an illustrative one-year range for
assumed Sharpe ratios. It reads the 2025+ data, which is already spent for the crypto strategies; the ETF
sleeves were chosen after a look at 2025-26 prices, so their part is partly in-sample. Nothing here is a
forecast.
"""

from __future__ import annotations

import argparse
import math

import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import DAILY, PER_YEAR, cagr, rules
from lab.research.diversifiers import CASH, RULES, SLEEVES, build_returns, load_prices, on_calendar
from lab.research.ensemble import COSTS
from lab.research.ensemble_two import FILTERS, build_legs
from lab.research.portfolio import CANDIDATE, ETH_DAILY, benchmark_returns
from lab.research.report import markdown_table
from lab.research.split import HOLDOUT_START

ACCOUNTS = ("incumbent", "shadow", "dollar-weak", "etf-sleeves")
ENSEMBLE = "ensemble (four accounts, 25% each)"
CRYPTO = "crypto only (first three, equal)"
ASSUMED_SHARPES = (0.0, 0.5, 1.0)
Z80 = 1.2816  # half-width of an 80% interval in standard deviations
MIN_DAYS = 30
CAPITAL = 40_000
FEE_LEVELS = (
    ("10 bps per side (the lab's assumption)", Costs(5.0, 5.0)),
    ("30 bps per side", Costs(20.0, 10.0)),
    ("60 bps per side (about Coinbase Advanced's entry taker fee plus slippage)", Costs(50.0, 10.0)),
    ("100 bps per side", Costs(80.0, 20.0)),
)
HOLD = ("BTC buy and hold", "50/50 BTC+ETH buy and hold", "60/40 SPY+IEF buy and hold")


def account_returns(
    btc: pd.DataFrame,
    eth: pd.DataFrame,
    series: dict[str, pd.DataFrame],
    prices: dict[str, pd.Series],
    costs: Costs = COSTS,
) -> pd.DataFrame:
    """The four accounts' backtest returns on common calendar days, plus the two mixes."""
    sleeves = build_returns(btc, eth, series, prices, costs)
    legs = build_legs(btc, eth, series, costs)
    bars = btc.sort_values(EVENT_TIME).reset_index(drop=True)
    incumbent = backtest(bars, rules(bars["close"])[INCUMBENT], costs).returns
    frame = pd.DataFrame(
        {
            "incumbent": incumbent.reindex(sleeves.index),
            "shadow": legs[CANDIDATE].returns.reindex(sleeves.index),
            "dollar-weak": legs["dollar-weak"].returns.reindex(sleeves.index),
            "etf-sleeves": sleeves[list(SLEEVES)].mean(axis=1),
        }
    ).dropna()
    frame[ENSEMBLE] = frame[list(ACCOUNTS)].mean(axis=1)
    frame[CRYPTO] = frame[list(ACCOUNTS[:3])].mean(axis=1)
    return frame.join(buy_and_hold(btc, eth, prices, frame.index))


def buy_and_hold(
    btc: pd.DataFrame, eth: pd.DataFrame, prices: dict[str, pd.Series], index: pd.DatetimeIndex
) -> pd.DataFrame:
    """Passive comparisons on the same days: BTC, 50/50 BTC and ETH, and 60/40 stocks and bonds."""
    coin = btc.set_index(EVENT_TIME)["close"].pct_change().reindex(index)
    stocks_bonds = 0.6 * prices["SPY"].pct_change() + 0.4 * prices["IEF"].pct_change()
    return pd.DataFrame(
        {
            HOLD[0]: coin,
            HOLD[1]: benchmark_returns(btc, eth, index),
            HOLD[2]: on_calendar(stocks_bonds, index),
        }
    )


def figures(returns: pd.Series) -> list[float]:
    """Sharpe, annual volatility, maximum drawdown and CAGR."""
    return [
        annualized_sharpe(returns, PER_YEAR),
        float(returns.std(ddof=1) * math.sqrt(PER_YEAR)),
        max_drawdown(returns),
        cagr(returns),
    ]


def period_section(frame: pd.DataFrame, title: str) -> str:
    """One period's table, or a note that it has too few days."""
    if len(frame) < MIN_DAYS:
        return f"## {title}\n\nToo few days of data ({len(frame)}) to show."
    head = f"## {title}: {frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d} ({len(frame)} days)"
    rows = [[name, *figures(frame[name])] for name in frame]
    return f"{head}\n\n" + markdown_table(["strategy", "Sharpe", "annual vol", "max DD", "CAGR"], rows)


def range_section(volatility: float) -> str:
    """An illustrative one-year range for assumed true Sharpe ratios (a normal approximation)."""
    rows = []
    for sharpe in ASSUMED_SHARPES:
        centre = sharpe * volatility
        low, high = centre - Z80 * volatility, centre + Z80 * volatility
        rows.append([sharpe, centre, low, high, f"{CAPITAL * low:,.0f} to {CAPITAL * high:,.0f}"])
    table = markdown_table(
        ["assumed true Sharpe", "expected return", "low (10th pct)", "high (90th pct)", f"{CAPITAL:,} USD"],
        rows,
    )
    return (
        f"## Illustrative one-year range (volatility {volatility:.0%})\n\n{table}\n\n"
        "A normal approximation: real crashes are fatter-tailed, so drawdowns can be worse. The historical "
        "Sharpe is not the right assumption; plan around the 0.5 row."
    )


def fee_section(rows: list[list[object]]) -> str:
    """The ensemble's full-history figures at higher trading costs."""
    table = markdown_table(["trading cost", "Sharpe", "annual vol", "max DD", "CAGR"], rows)
    return (
        f"## Fee sensitivity: the four-account ensemble, full history\n\n{table}\n\n"
        "The cost applies to every trade of the crypto accounts and to the ETF sleeves' switches (the ETFs "
        "usually trade commission-free, so this is conservative for them). Buy and hold pays none. Spreads "
        "on the ETFs, withdrawal fees and taxes are not modelled."
    )


def hypothetical_text(
    frame: pd.DataFrame, split: pd.Timestamp = HOLDOUT_START, fees: list[list[object]] | None = None
) -> str:
    """The report: the mix before and after `split`, the correlations, fee sensitivity and the range."""
    correlations = markdown_table(
        ["", *frame.columns], [[name, *frame.corr()[name].tolist()] for name in frame]
    )
    volatility = figures(frame[ENSEMBLE])[1]
    return "\n\n".join(
        [
            "# Hypothetical ensemble of the four paper accounts",
            "Generated by `lab research hypothetical`. Equal weight (25% each) of the incumbent, the shadow "
            "candidate, `dollar-weak` and the three ETF sleeves, from their backtests with 10 bps per side, "
            "rebalanced daily. **Descriptive, not a forecast.** It reads 2025+ data, which is spent for the "
            "crypto strategies; the ETF sleeves were chosen after a look at 2025-26 prices, so the second "
            "period flatters them.",
            period_section(frame[frame.index < split], "Research period"),
            period_section(frame[frame.index >= split], "Holdout period"),
            period_section(frame, "Full history"),
            "## Correlation of daily returns\n\n" + correlations,
            *([fee_section(fees)] if fees else []),
            range_section(volatility),
        ]
    )


def hypothetical_report(store: Store, _args: argparse.Namespace) -> str:
    """The report from the stored data (full history, including 2025+)."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    tickers = {t for rule in RULES.values() for t, _, _ in rule} | {CASH}
    prices = {t: load_prices(store, t) for t in tickers}
    fees = [
        [label, *figures(account_returns(btc, eth, series, prices, costs)[ENSEMBLE])]
        for label, costs in FEE_LEVELS
    ]
    return hypothetical_text(account_returns(btc, eth, series, prices), fees=fees)
