"""The short-side trend rule (milestone P3): the shadow candidate's signal allowed to go short on perpetuals.

Pre-registered in docs/research/preregistration-short-trend.md before it was run. Both strategies are run as
perpetual positions with Binance funding charged (longs pay, shorts receive), on 2020-01-01 to 2024-12-31,
and the short rule earns a place only under the three pre-registered conditions, one of which is scored by
the challenge simulator with both P2 layers on the owner's decision sub-family. One trial (56 in total).
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs, backtest
from lab.backtest.metrics import annualized_sharpe, max_drawdown
from lab.data.cli import store_for
from lab.data.store import EVENT_TIME, Store
from lab.errors import LabError
from lab.exit_codes import EXIT_NOT_PASSED, EXIT_OK
from lab.research.classical import DAILY, PER_YEAR, sma_trend, vol_target
from lab.research.ensemble import stats_row
from lab.research.improve import Leg, average
from lab.research.portfolio import ENSEMBLE_WINDOWS, ETH_DAILY, judge, yearly_rows
from lab.research.prop import DECISION_COSTS, Layers, Paths, decision_family, score_rules, summarise
from lab.research.report import markdown_table, write_report
from lab.research.split import HOLDOUT_START, training

CANDIDATE, SHORT = "candidate (perpetual, funded)", "short-trend"
N_TRIALS = 56
START = pd.Timestamp("2020-01-01", tz="UTC")
COINS = (
    ("BTC-USD", DAILY, "binance/um/funding/BTCUSDT"),
    ("ETH-USD", ETH_DAILY, "binance/um/funding/ETHUSDT"),
)
HOURLY = {"BTC-USD": "coinbase/candles/BTC-USD/3600", "ETH-USD": "binance/spot/klines/ETHUSDT/1h"}
STUDY = "short-trend-holdout"
RECORDS = Path("docs/research/holdout-records.jsonl")
RESULTS = Path("docs/research/results/short-trend-holdout.md")
BOTH = Layers(True, True)


def trend_mean(close: pd.Series) -> pd.Series:
    """The mean of the four SMA trend indicators (0, 0.25, 0.5, 0.75 or 1)."""
    return pd.concat([sma_trend(close, w) for w in ENSEMBLE_WINDOWS], axis=1).mean(axis=1)


def long_rule(close: pd.Series) -> pd.Series:
    """The shadow candidate: long in proportion to the trend mean, volatility targeted."""
    return trend_mean(close) * vol_target(close)


def short_rule(close: pd.Series) -> pd.Series:
    """Fully long when every average says up, fully short when every one says down, scaled between."""
    return (2.0 * trend_mean(close) - 1.0) * vol_target(close)


RULES = {CANDIDATE: long_rule, SHORT: short_rule}


def daily_funding(frame: pd.DataFrame) -> pd.Series:
    """Funding paid during each UTC day: the sum of that day's rates (longs pay, shorts receive)."""
    ordered = frame.sort_values(EVENT_TIME)
    day = pd.to_datetime(ordered[EVENT_TIME]).dt.normalize()
    return ordered["funding_rate"].astype(float).groupby(day).sum()


class CoinLegs(NamedTuple):
    """One coin's bars, funding and both rules' legs."""

    bars: pd.DataFrame
    legs: dict[str, Leg]


def coin_legs(frame: pd.DataFrame, funding: pd.DataFrame, costs: Costs) -> CoinLegs:
    """Both rules on one coin, funding charged per bar."""
    bars = frame.sort_values(EVENT_TIME).reset_index(drop=True)
    per_day = daily_funding(funding).reindex(pd.DatetimeIndex(bars[EVENT_TIME])).fillna(0.0)
    per_bar = pd.Series(per_day.to_numpy(), index=bars.index)
    legs = {}
    for name, rule in RULES.items():
        position = rule(bars["close"])
        result = backtest(bars, position, costs, funding=per_bar)
        held = position.shift(1).fillna(0.0)
        held.index = result.returns.index
        legs[name] = Leg(result.returns, held)
    return CoinLegs(bars, legs)


def build(frames: dict[str, pd.DataFrame], funding: dict[str, pd.DataFrame], costs: Costs) -> dict:
    """Per coin legs, and the two strategies' combined legs on common dates from START."""
    coins = {coin: coin_legs(frames[coin], funding[coin], costs) for coin, _, _ in COINS}
    combined = {}
    for name in RULES:
        leg = average(coins["BTC-USD"].legs[name], coins["ETH-USD"].legs[name])
        index = leg.returns.index[leg.returns.index >= START]
        combined[name] = Leg(leg.returns.reindex(index), leg.held.reindex(index))
    return {"coins": coins, "combined": combined}


def intraday_extremes(store: Store, dataset: str) -> pd.DataFrame:
    """Each day's lowest low and highest high as returns relative to the previous day's last close."""
    bars = store.read(dataset).sort_values(EVENT_TIME).reset_index(drop=True)
    day = pd.to_datetime(bars[EVENT_TIME]).dt.normalize()
    close = bars["close"].astype(float)
    previous = close.groupby(day).last().shift(1).reindex(day).to_numpy()
    low = pd.Series(bars["low"].astype(float).to_numpy() / previous - 1.0, index=day.to_numpy())
    high = pd.Series(bars["high"].astype(float).to_numpy() / previous - 1.0, index=day.to_numpy())
    return pd.DataFrame({"low": low.groupby(level=0).min(), "high": high.groupby(level=0).max()})


def worst_intraday(store: Store, coins: dict[str, CoinLegs], name: str, index: pd.Index) -> np.ndarray:
    """The day's worst intraday return of a strategy, sign-aware per coin (a short's worst is the high).

    Each coin's held position is applied to its own extreme and the two halves are summed, which is at
    least as bad as the true joint worst point. Days without hourly data get NaN (the daily close is used).
    """
    total = pd.Series(0.0, index=index)
    for coin, dataset in HOURLY.items():
        try:
            extremes = intraday_extremes(store, dataset).reindex(index)
        except LabError:
            return np.full(len(index), np.nan)
        held = coins[coin].legs[name].held.reindex(index).fillna(0.0)
        worst = np.where(held >= 0, held * extremes["low"], held * extremes["high"])
        total = total + 0.5 * pd.Series(worst, index=index)
    return total.to_numpy()


def paths_for(store: Store, built: dict, name: str) -> Paths:
    """Daily and worst-intraday paths of one strategy for the challenge simulator."""
    leg = built["combined"][name]
    daily = leg.returns.to_numpy()
    intraday = worst_intraday(store, built["coins"], name, leg.returns.index)
    return Paths.from_daily(daily, np.where(np.isnan(intraday), daily, np.minimum(daily, intraday)))


class SubFamily(NamedTuple):
    """A strategy's weak-quartile figures on the decision sub-family with both layers."""

    name: str
    weak_pass: float
    weak_survive: float
    median_days: float


def sub_family_scores(store: Store, built: dict, start: pd.Timestamp | None = None) -> list[SubFamily]:
    """Both strategies through the no-clock, static-floor cells with the sizer and guard."""
    out = []
    for name in RULES:
        paths = paths_for(store, built, name)
        if start is not None:
            paths = paths.window(np.asarray(built["combined"][name].returns.index >= start))
        scores = [s for s in (score_rules(paths, r, BOTH) for r in decision_family()) if s]
        summary = summarise(name, 1.0, scores) if scores else None
        out.append(
            SubFamily(name, *(summary.weak_pass, summary.weak_survive, summary.median_days))
            if summary
            else SubFamily(name, float("nan"), float("nan"), float("nan"))
        )
    return out


def not_worse(a: float, b: float) -> bool:
    """`a` at least `b`, with NaN counting as worse."""
    return not np.isnan(a) and not np.isnan(b) and a >= b


def load(store: Store, cut=training) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """Bars and funding per coin, cut by `cut` (the pre-2025 training cut by default)."""
    frames, funding = {}, {}
    for coin, dataset, fund in COINS:
        frames[coin] = cut(store.read(dataset))
        frames[coin][EVENT_TIME] = pd.to_datetime(frames[coin][EVENT_TIME])
        funding[coin] = cut(store.read(fund))
    return frames, funding


def decision_text(verdict, sub: list[SubFamily]) -> str:
    """The pre-registered outcome in words."""
    base, short = sub[0], sub[1]
    conditions = [
        ("Deflated Sharpe at 56 trials at least 0.75", verdict.dsr >= 0.75),
        ("sub-family pass rate not lower than the candidate's", not_worse(short.weak_pass, base.weak_pass)),
        ("sub-family funded survival not lower", not_worse(short.weak_survive, base.weak_survive)),
        ("maximum drawdown no larger", verdict.drawdown_ok),
    ]
    rows = markdown_table(["condition", "holds"], [[c, h] for c, h in conditions])
    earned = all(h for _, h in conditions)
    verdict_text = (
        "**`short-trend` earns a place** and is to be run once on the 2025+ holdout "
        "(`lab research short-trend-holdout --confirm-one-shot`)."
        if earned
        else "**`short-trend` does not earn a place**; the long/flat candidate stays the base strategy."
    )
    return f"{verdict_text}\n\n{rows}"


def funding_totals(coins: dict[str, CoinLegs], funding: dict[str, pd.DataFrame]) -> dict[str, float]:
    """Funding paid by each strategy over the window, as a fraction of capital (half per coin)."""
    out = {}
    for name in RULES:
        total = 0.0
        for coin, legs in coins.items():
            held = legs.legs[name].held
            total += float((held * daily_funding(funding[coin]).reindex(held.index).fillna(0.0)).sum())
        out[name] = total / 2
    return out


SUB_COLUMNS = ["strategy", "P(pass), weak quartile", "P(survive 1y), weak quartile", "median days"]
STATS_COLUMNS = ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"]


def short_trend_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study on 2020-2024 data."""
    frames, funding = load(store)
    main = build(frames, funding, Costs(5.0, 5.0))
    returns = pd.DataFrame({n: leg.returns for n, leg in main["combined"].items()})
    verdict = judge(returns, CANDIDATE, (SHORT,), N_TRIALS)[0]
    at_decision = build(frames, funding, Costs(20.0, 10.0))
    sub = sub_family_scores(store, at_decision)
    funding_paid = funding_totals(main["coins"], funding)
    return "\n\n".join(
        [
            "# Short-side trend rule against the long/flat candidate (both on perpetuals with funding)",
            "Generated by `lab research short-trend`. Pre-registered in "
            f"`docs/research/preregistration-short-trend.md` before it was run. {len(returns)} daily bars, "
            f"{returns.index.min():%Y-%m-%d} to {returns.index.max():%Y-%m-%d}, the same dates for "
            "both rows; "
            "10 bps per side with Binance funding charged (longs pay, shorts receive). The 2025+ "
            "holdout is not "
            "read.",
            decision_text(verdict, sub),
            "## Headline numbers (10 bps per side)",
            markdown_table(
                ["strategy", "Sharpe", "annual vol", "max DD", "CAGR"],
                [stats_row(n, returns[n]) for n in returns],
            ),
            "## Against the candidate (20-day block bootstrap; Deflated Sharpe at 56 trials)",
            markdown_table(
                ["P(Sharpe > candidate)", "drawdown no larger", "DSR", "replaces"],
                [[verdict.p_better, verdict.drawdown_ok, verdict.dsr, verdict.qualifies]],
            ),
            f"## Challenge simulator, decision sub-family with both P2 layers ({DECISION_COSTS} per side)",
            markdown_table(
                ["strategy", "P(pass), weak quartile", "P(survive 1y), weak quartile", "median days"],
                [list(s) for s in sub],
            ),
            "## Funding paid over the window (fraction of capital; negative means received)",
            markdown_table(["strategy", "funding paid"], [[n, v] for n, v in funding_paid.items()]),
            "## Sharpe by calendar year",
            markdown_table(["year", *returns.columns], yearly_rows(returns)),
            "A short-side rule is handicapped by the 2020-21 bull market and helped by 2022; the yearly "
            "table shows which years carry the result.",
        ]
    )


class HoldoutResult(NamedTuple):
    """The one-shot holdout figures and verdict."""

    days: int
    sharpe: float
    max_dd: float
    candidate_max_dd: float
    sub: list[SubFamily]
    confirmed: bool


def holdout_test(store: Store, start: pd.Timestamp = HOLDOUT_START) -> HoldoutResult:
    """Run both strategies over all history and judge the short rule from `start` on."""
    frames, funding = load(store, cut=lambda f: f)
    built = build(frames, funding, Costs(5.0, 5.0))
    inside = {n: leg.returns[leg.returns.index >= start] for n, leg in built["combined"].items()}
    sharpe = annualized_sharpe(inside[SHORT], PER_YEAR)
    dd, base_dd = max_drawdown(inside[SHORT]), max_drawdown(inside[CANDIDATE])
    sub = sub_family_scores(store, build(frames, funding, Costs(20.0, 10.0)), start)
    confirmed = (
        sharpe > 0
        and dd <= base_dd
        and not_worse(sub[1].weak_pass, sub[0].weak_pass)
        and not_worse(sub[1].weak_survive, sub[0].weak_survive)
    )
    return HoldoutResult(len(inside[SHORT]), sharpe, dd, base_dd, sub, confirmed)


def holdout_text(result: HoldoutResult) -> str:
    """The report for one holdout run."""
    verdict = (
        "**Confirmed**: `short-trend` is recommended to the owner as the base strategy for the pilot plan "
        "(nothing changes automatically)."
        if result.confirmed
        else "**Not confirmed**: the long/flat candidate stays the base strategy."
    )
    return "\n\n".join(
        [
            "# One-shot holdout: the short-side trend rule",
            f"Run once on {result.days} daily bars from {HOLDOUT_START:%Y-%m-%d}; conditions fixed before "
            "the holdout was read (`docs/research/preregistration-short-trend.md`): positive holdout Sharpe, "
            "drawdown no larger than the candidate's, and sub-family pass rate and survival not lower.",
            verdict,
            markdown_table(
                ["measure", "value"],
                [
                    ["Sharpe", result.sharpe],
                    ["max drawdown", result.max_dd],
                    ["candidate max drawdown", result.candidate_max_dd],
                ],
            ),
            markdown_table(
                ["strategy", "P(pass), weak quartile", "P(survive 1y), weak quartile", "median days"],
                [list(s) for s in result.sub],
            ),
        ]
    )


def cmd_holdout(root: Path, args: argparse.Namespace) -> int:
    """Run the short rule once on the holdout; refuses a second run."""
    if not args.confirm_one_shot:
        raise LabError("the holdout can be run once; pass --confirm-one-shot to run it")
    records = root / RECORDS
    if records.exists() and any(STUDY in line for line in records.read_text(encoding="utf-8").splitlines()):
        raise LabError(f"the holdout was already run for {STUDY}; see {RESULTS}")
    result = holdout_test(store_for(root, args))
    write_report(root / RESULTS, holdout_text(result) + "\n")
    records.parent.mkdir(parents=True, exist_ok=True)
    row = {
        "candidate": SHORT,
        "study": STUDY,
        "ran_at": datetime.now(UTC).isoformat(),
        "confirmed": result.confirmed,
    }
    row.update(days=result.days, sharpe=result.sharpe, max_dd=result.max_dd)
    with records.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return EXIT_OK if result.confirmed else EXIT_NOT_PASSED
