"""XRP and SOL: four agents and descriptive analytics (trials 65 to 68, the ensemble would be 69).

Pre-registered in docs/research/preregistration-altcoins.md before any SOL result was computed. The universe
is fixed at BTC, ETH, XRP and SOL (Binance spot daily bars). Every row starts on 2021-01-01 and uses pre-2025
data only. The agents are research rules with a daily position of their own, not trained agents.
"""

from __future__ import annotations

import argparse
import math

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.backtest.metrics import max_drawdown
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.basket import equal_mix
from lab.research.classical import DAILY, PER_YEAR
from lab.research.ensemble import COSTS, Study, known_indicator, leg_from_position, render_study
from lab.research.ensemble_three import XRP_DAILY
from lab.research.improve import Leg, average, run_leg
from lab.research.moments import annual_vol, judge_all
from lab.research.portfolio import CANDIDATE, ETH_DAILY, ensemble_rule
from lab.research.report import markdown_table
from lab.research.split import training

SOL_DAILY = "binance/spot/klines/SOLUSDT/1d"
COIN_DATASETS = {"BTC-USD": DAILY, "ETH-USD": ETH_DAILY, "XRP-USD": XRP_DAILY, "SOL-USD": SOL_DAILY}
FUNDING_DATASETS = {
    "BTC-USD": "binance/um/funding/BTCUSDT",
    "ETH-USD": "binance/um/funding/ETHUSDT",
    "XRP-USD": "binance/um/funding/XRPUSDT",
    "SOL-USD": "binance/um/funding/SOLUSDT",
}
START = pd.Timestamp("2021-01-01", tz="UTC")
ADDITIVE = ("sol-trend", "xrp-sol-trend")
REPLACEMENTS = ("four-coin", "breadth")
N_TRIALS = 69  # 57 used, 3 reserved for P7, the four agents, and the possible ensemble
BREADTH_DAYS, BREADTH_MIN = 100, 2
HIGH_COSTS = Costs(20.0, 10.0)  # 30 bps per side, descriptive only
STUDY = Study(
    "Altcoin study: XRP and SOL agents",
    "altcoins",
    "docs/research/preregistration-altcoins.md",
    ADDITIVE,
    N_TRIALS,
)


def dated_close(frame: pd.DataFrame) -> pd.Series:
    """A coin's closes indexed by bar start (UTC), in time order."""
    ordered = frame.sort_values(EVENT_TIME)
    return pd.Series(
        ordered["close"].astype(float).to_numpy(),
        index=pd.DatetimeIndex(pd.to_datetime(ordered[EVENT_TIME], utc=True)),
    )


def breadth_series(frames: dict[str, pd.DataFrame], lag_days: int = 1) -> tuple[pd.DataFrame, pd.Series]:
    """How many of the coins closed above their own 100-day average, and the flag 'at least two did'.

    Computed on the dates all coins share; a bar's close is known one day after its start (daily convention),
    so the returned frame carries that availability for `known_indicator`. With `lag_days=0` the flag from a
    bar's close is available to that bar's own position, the alignment of the trend signal (trial 161).
    """
    above = {}
    for product, frame in frames.items():
        close = dated_close(frame)
        above[product] = (close > close.rolling(BREADTH_DAYS).mean()).astype(float)
    count = pd.DataFrame(above).dropna().sum(axis=1)
    series = pd.DataFrame(
        {
            EVENT_TIME: count.index,
            AVAILABLE_AT: count.index + pd.Timedelta(days=lag_days),
            "value": count.to_numpy(),
        }
    )
    return series, count.ge(BREADTH_MIN).reset_index(drop=True)


def breadth_leg(frames: dict[str, pd.DataFrame], costs: Costs, lag_days: int = 1) -> Leg:
    """The candidate (BTC and ETH, half each) held only while the breadth flag is on."""
    series, flag = breadth_series(frames, lag_days)
    legs = []
    for product in ("BTC-USD", "ETH-USD"):
        bars = frames[product].sort_values(EVENT_TIME).reset_index(drop=True)
        known = known_indicator(pd.DatetimeIndex(bars[EVENT_TIME]), series, flag).to_numpy()
        position = ensemble_rule(bars["close"]) * pd.Series(known, index=bars.index)
        legs.append(leg_from_position(bars, position, costs))
    return average(legs[0], legs[1])


def build_legs(frames: dict[str, pd.DataFrame], costs: Costs = COSTS) -> dict[str, Leg]:
    """The candidate, the XRP context leg and the four agents on their common dates from 2021-01-01."""
    each = {product: run_leg(frame, ensemble_rule, costs) for product, frame in frames.items()}
    legs = {
        CANDIDATE: average(each["BTC-USD"], each["ETH-USD"]),
        "xrp-trend": each["XRP-USD"],
        "sol-trend": each["SOL-USD"],
        "xrp-sol-trend": average(each["XRP-USD"], each["SOL-USD"]),
        "four-coin": equal_mix(list(each.values())),
        "breadth": breadth_leg(frames, costs),
    }
    common = legs["four-coin"].returns.index
    for leg in legs.values():
        common = common.intersection(leg.returns.index)
    common = common[common >= START]
    return {name: Leg(leg.returns.reindex(common), leg.held.reindex(common)) for name, leg in legs.items()}


def replacement_text(judged: list) -> str:
    """The pre-registered outcome for the two replacement agents in words."""
    wins = [j.verdict.name for j in judged if j.verdict.qualifies]
    reducers = [j.verdict.name for j in judged if j.risk_reducer and not j.verdict.qualifies]
    if not wins and not reducers:
        return "**Neither replacement agent qualifies.** The candidate stays."
    parts = [f"`{n}` meets the replacement rule" for n in wins]
    parts += [f"`{n}` meets the risk-reducer rule" for n in reducers]
    return "**" + "; ".join(parts) + ".**"


def replacement_section(returns: pd.DataFrame) -> list[str]:
    """The two replacement agents against the candidate, under both pre-registered rules."""
    judged = judge_all(returns[[CANDIDATE, *REPLACEMENTS]], REPLACEMENTS, N_TRIALS)
    rows = [
        [
            j.verdict.name,
            j.verdict.p_better,
            j.verdict.drawdown_ok,
            j.verdict.dsr,
            j.vol_ratio,
            j.verdict.qualifies,
            j.risk_reducer,
        ]
        for j in judged
    ]
    return [
        "## Replacement agents against the candidate",
        replacement_text(judged),
        markdown_table(
            [
                "agent",
                "P(Sharpe > candidate)",
                "drawdown no larger",
                "DSR",
                "vol ratio",
                "replaces",
                "risk reducer",
            ],
            rows,
        ),
    ]


def cost_rows(frames: dict[str, pd.DataFrame]) -> list[list[object]]:
    """Descriptive: the coin-holding agents at 30 bps per side next to 10 bps (Sharpe and CAGR)."""
    cheap, dear = build_legs(frames, COSTS), build_legs(frames, HIGH_COSTS)
    rows = []
    for name in ("xrp-trend", "sol-trend", "four-coin", "breadth", CANDIDATE):
        row = [name]
        for legs in (cheap, dear):
            r = legs[name].returns
            row += [
                float(r.mean() / r.std(ddof=1) * math.sqrt(PER_YEAR)),
                float((1 + r).prod() ** (PER_YEAR / len(r)) - 1),
            ]
        rows.append(row)
    return rows


def coin_returns(frames: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Close-to-close returns of the four coins on their common dates from 2021-01-01."""
    out = {}
    for product, frame in frames.items():
        close = dated_close(frame)
        out[product] = close.pct_change()
    table = pd.DataFrame(out).dropna()
    return table[table.index >= START]


def yearly_funding(frame: pd.DataFrame) -> float:
    """Mean annual funding paid by a long position: the summed daily rates, averaged, times 365."""
    ordered = frame.sort_values(EVENT_TIME)
    day = pd.to_datetime(ordered[EVENT_TIME]).dt.normalize()
    daily = ordered["funding_rate"].astype(float).groupby(day).sum()
    return float(daily[daily.index >= START].mean() * 365)


def analytics(frames: dict[str, pd.DataFrame], funding: dict[str, pd.DataFrame]) -> list[str]:
    """Descriptive tables: risk, correlation and funding of the four coins (never a decision input)."""
    returns = coin_returns(frames)
    btc = returns["BTC-USD"]
    risk = [
        [
            product,
            annual_vol(returns[product]),
            max_drawdown(returns[product]),
            float(returns[product].min()),
            float(returns[product].cov(btc) / btc.var()),
            yearly_funding(funding[product]),
        ]
        for product in returns
    ]
    pairs = [(a, b) for i, a in enumerate(returns.columns) for b in returns.columns[i + 1 :]]
    by_year = [
        [int(year), float(np.mean([group[a].corr(group[b]) for a, b in pairs]))]
        for year, group in returns.groupby(returns.index.year)
    ]
    return [
        "## Descriptive analytics (context only; no decision uses these)",
        f"{len(returns)} common days from 2021-01-01, buy and hold, no costs.",
        markdown_table(
            [
                "coin",
                "annual vol",
                "max DD (hold)",
                "worst day",
                "beta to BTC",
                "mean annual funding paid by a long",
            ],
            risk,
        ),
        "### Correlation of daily returns",
        markdown_table(["", *returns.columns], [[c, *returns.corr()[c].tolist()] for c in returns.columns]),
        "### Average pairwise correlation by calendar year",
        markdown_table(["year", "average of the six pairs"], by_year),
    ]


def load(store: Store) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """Pre-2025 bars and funding of the four coins."""
    frames = {product: training(store.read(dataset)) for product, dataset in COIN_DATASETS.items()}
    for frame in frames.values():
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    funding = {product: training(store.read(dataset)) for product, dataset in FUNDING_DATASETS.items()}
    return frames, funding


def altcoins_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study: additive agents by the entry rule, replacements against the candidate."""
    frames, funding = load(store)
    legs = build_legs(frames)
    returns = pd.DataFrame({name: leg.returns for name, leg in legs.items()})
    sections = [
        render_study(STUDY, legs),
        *replacement_section(returns),
        "## Descriptive: costs at 10 bps and 30 bps per side (not a decision input)",
        markdown_table(
            ["agent", "Sharpe at 10 bps", "CAGR at 10 bps", "Sharpe at 30 bps", "CAGR at 30 bps"],
            cost_rows(frames),
        ),
        *analytics(frames, funding),
    ]
    return "\n\n".join(sections)
