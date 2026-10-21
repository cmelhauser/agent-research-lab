"""Does the gate / thread-parity machinery transfer to 17 years of multi-asset trend?

Pre-registered in docs/research/preregistration-longhistory.md before any result was computed (trials 93 and
94). Thirty-three long-or-flat trend agents (three textbook rules on eleven ETFs), the crypto gate and thread
parity applied to them unchanged, judged against the equal mix of every agent over 2008-2024. Nothing from
2025 on is read.
"""

from __future__ import annotations

import argparse
import math
from typing import NamedTuple

import pandas as pd

from lab.backtest.metrics import max_drawdown
from lab.data.store import Store
from lab.research.diversifiers import load_prices
from lab.research.gate import VARIANTS, net_returns, state_features, walk_forward
from lab.research.moments import judge_all
from lab.research.report import markdown_table
from lab.research.split import HOLDOUT_START
from lab.research.variants import thread_parity

TICKERS = ("SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "LQD", "GLD", "VNQ", "DBC")
RULES = ("sma100", "sma200", "mom252")
EVAL_START = pd.Timestamp("2008-01-01", tz="UTC")
TARGET_VOL, VOL_DAYS, TRADING_DAYS, AGENT_COST = 0.10, 20, 252, 0.0005
N_TRIALS = 94
BASE = "all-agents"
GATE, PARITY = "gate-trailing-etf", "thread-parity-etf"
MAX_VOL_RATIO, MIN_P = 0.90, 0.40
PERIODS = (
    ("2008-2012", "2008-01-01", "2012-12-31"),
    ("2013-2018", "2013-01-01", "2018-12-31"),
    ("2019-2024", "2019-01-01", "2024-12-31"),
)


def signal(close: pd.Series, rule: str) -> pd.Series:
    """1 while the rule is long, else 0."""
    if rule == "mom252":
        return (close / close.shift(252) - 1.0 > 0).astype(float)
    window = int(rule.removeprefix("sma"))
    return (close > close.rolling(window).mean()).astype(float)


def agent_return(close: pd.Series, rule: str) -> pd.Series:
    """A volatility-sized long-or-flat agent's daily net returns: decided at a close, traded at the next one,
    so held for the return after that (the daily-bar convention of the diversifier sleeves)."""
    daily = close.pct_change()
    sigma = daily.rolling(VOL_DAYS).std() * math.sqrt(TRADING_DAYS)
    position = (signal(close, rule) * (TARGET_VOL / sigma).clip(upper=1.0)).fillna(0.0)
    traded = position.shift(1).fillna(0.0)
    return position.shift(2).fillna(0.0) * daily.fillna(0.0) - AGENT_COST * traded.diff().abs().fillna(0.0)


def prices(store: Store) -> pd.DataFrame:
    """Adjusted closes of the eleven ETFs on their common days before the holdout."""
    columns = {t: load_prices(store, t) for t in TICKERS}
    frame = pd.DataFrame(columns).dropna()
    frame.index = pd.DatetimeIndex(pd.to_datetime(frame.index, utc=True))
    return frame[frame.index < HOLDOUT_START]


def agents_frame(close: pd.DataFrame) -> pd.DataFrame:
    """The 33 agents' returns, after the 252-day burn-in."""
    columns = {f"{t}-{rule}": agent_return(close[t], rule) for t in close for rule in RULES}
    return pd.DataFrame(columns).iloc[TRADING_DAYS:]


class Sharpe(NamedTuple):
    """Sharpe, volatility and maximum drawdown on trading-day returns."""

    sharpe: float
    vol: float
    drawdown: float


def stats(returns: pd.Series) -> Sharpe:
    """Annualised on 252 trading days."""
    spread = float(returns.std(ddof=1))
    sharpe = float(returns.mean()) / spread * math.sqrt(TRADING_DAYS) if spread else 0.0
    return Sharpe(sharpe, spread * math.sqrt(TRADING_DAYS), max_drawdown(returns))


def transfers(name: str, base: str, frame: pd.DataFrame, judged) -> bool:
    """The pre-registered rule for one candidate (see the module docstring)."""
    ok = judged.vol_ratio <= MAX_VOL_RATIO and judged.verdict.drawdown_ok and judged.verdict.p_better >= MIN_P
    if name == GATE:
        ok = ok and stats(frame[name]).sharpe >= stats(frame[base]).sharpe
    return bool(ok)


def evaluation(close: pd.DataFrame) -> pd.DataFrame:
    """The base and both candidates from the evaluation start."""
    returns = agents_frame(close)
    features = state_features(close["SPY"].reindex(returns.index), returns.mean(axis=1))
    gate = net_returns(walk_forward(VARIANTS[0], returns, features, EVAL_START).weights, returns)
    parity = net_returns(thread_parity(returns, EVAL_START), returns)
    frame = pd.DataFrame(
        {
            BASE: returns.mean(axis=1),
            GATE: gate,
            PARITY: parity,
            "SPY buy and hold": close["SPY"].pct_change(),
        }
    )
    return frame[frame.index >= EVAL_START].dropna()


def period_rows(frame: pd.DataFrame) -> list[list[object]]:
    """Sharpe, volatility and drawdown of every column in each sub-period."""
    rows = []
    for label, start, end in PERIODS:
        part = frame[
            (frame.index >= pd.Timestamp(start, tz="UTC")) & (frame.index <= pd.Timestamp(end, tz="UTC"))
        ]
        for name in frame:
            s = stats(part[name])
            rows.append([label, name, s.sharpe, s.vol, s.drawdown])
    return rows


def longhistory_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered transfer test."""
    close = prices(store)
    frame = evaluation(close)
    judged = {
        j.verdict.name: j for j in judge_all(frame[[BASE, GATE, PARITY]], (GATE, PARITY), N_TRIALS, base=BASE)
    }
    verdicts = {name: transfers(name, BASE, frame, judged[name]) for name in (GATE, PARITY)}
    headline = [[name, *stats(frame[name])] for name in frame]
    table = [
        [name, j.verdict.p_better, j.verdict.drawdown_ok, j.vol_ratio, j.verdict.dsr, verdicts[name]]
        for name, j in judged.items()
    ]
    span = f"{frame.index.min():%Y-%m-%d} to {frame.index.max():%Y-%m-%d}"
    moved = [n for n, v in verdicts.items() if v]
    decision = (
        "**Transfers: " + ", ".join(f"`{n}`" for n in moved) + ".**"
        if moved
        else "**Neither candidate transfers.**"
    )
    return "\n\n".join(
        [
            "# Long-history transfer test: 33 multi-asset trend agents",
            "Generated by `lab research longhistory`. Pre-registered in "
            "`docs/research/preregistration-longhistory.md` before any result was computed (trials 93 "
            f"and 94, Deflated Sharpe at {N_TRIALS}). {len(frame)} trading days, {span}; 11 ETFs x 3 trend "
            "rules, volatility-sized, 5 bps per unit of position change; nothing from 2025 on is read.",
            decision,
            markdown_table(["strategy", "Sharpe", "annual vol", "max DD"], headline),
            "## The candidates against the equal mix of all agents",
            markdown_table(
                ["candidate", "P(Sharpe higher)", "drawdown no larger", "vol ratio", "DSR", "transfers"],
                table,
            ),
            "## By sub-period",
            markdown_table(["period", "strategy", "Sharpe", "annual vol", "max DD"], period_rows(frame)),
        ]
    )
