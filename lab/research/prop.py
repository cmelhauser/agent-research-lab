"""The challenge simulator: a strategy's returns run through a family of prop-firm rule sets.

Pre-registered in docs/research/preregistration-prop-simulator.md before it was run (milestone P1 of
docs/PLAN-prop.md). It is a harness, not a strategy: it adds no trials. Each rule set is a shape (phases,
daily cap, floor and its model, qualifying days, time limit, consistency cap); the family is the product of
the ranges, and a strategy is scored by its weak quartile across the family, never its best cell.
"""

from __future__ import annotations

import argparse
import itertools
import math
from typing import NamedTuple

import numpy as np
import pandas as pd

from lab.backtest.engine import Costs
from lab.data.store import EVENT_TIME, Store
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import DAILY, rules
from lab.research.diversifiers import CASH, RULES, load_prices
from lab.research.ensemble_two import FILTERS, build_legs
from lab.research.hypothetical import ACCOUNTS, CRYPTO, ENSEMBLE, HOLD, account_returns
from lab.research.portfolio import CANDIDATE, ETH_DAILY
from lab.research.report import markdown_table

HOURLY = {"incumbent": {"coinbase/candles/BTC-USD/3600": 1.0}}
HOURLY["shadow"] = {"coinbase/candles/BTC-USD/3600": 0.5, "binance/spot/klines/ETHUSDT/1h": 0.5}
HOURLY["dollar-weak"] = HOURLY["shadow"]
STRATEGIES = (*ACCOUNTS[:3], CRYPTO, ENSEMBLE, HOLD[0])
SIZES = (0.25, 0.5, 0.75, 1.0)
COST_LEVELS = (("10 bps", Costs(5.0, 5.0)), ("30 bps", Costs(20.0, 10.0)), ("60 bps", Costs(50.0, 10.0)))
DECISION_COSTS = "30 bps"
START = pd.Timestamp("2019-06-01", tz="UTC")
EVERY, HORIZON, FUNDED_DAYS, MIN_DECIDED = 14, 400, 365, 20
FEE, ACCOUNT, SPLIT = 800.0, 100_000.0, 0.8
SIGMA_DAYS, SIGMA_MULTIPLE, GUARD_FRACTION, GUARD_COST = 20, 3.0, 0.6, 0.001
# The size each strategy was given by the first run (docs/research/results/prop-simulator.md, 30 bps).
PICKED = {"incumbent": 0.5, "shadow": 1.0, "dollar-weak": 0.75, CRYPTO: 0.75, ENSEMBLE: 1.0, HOLD[0]: 0.75}


class Layers(NamedTuple):
    """Which execution layers are applied (docs/research/preregistration-prop-layers.md)."""

    sizer: bool = False
    guard: bool = False

    @property
    def label(self) -> str:
        """A short name for tables."""
        return {(False, False): "baseline", (True, False): "floor-sizer", (False, True): "daily-guard"}.get(
            (self.sizer, self.guard), "both"
        )


NONE, VARIANTS = Layers(), (Layers(), Layers(sizer=True), Layers(guard=True), Layers(True, True))


class RuleSet(NamedTuple):
    """One shape of evaluation."""

    phases: tuple[float, ...]
    cap: float
    floor: float
    trailing: bool
    qualifying: tuple[int, float]
    time_limit: int | None
    consistency: float | None

    @property
    def label(self) -> str:
        """A short name for tables."""
        return (
            f"{len(self.phases)}-step cap {self.cap:.0%} floor {self.floor:.0%} "
            f"{'trailing' if self.trailing else 'static'}"
        )


def family() -> list[RuleSet]:
    """The 192 pre-registered rule sets."""
    return [
        RuleSet(*combo)
        for combo in itertools.product(
            ((0.10,), (0.10, 0.05)),
            (0.03, 0.05),
            (0.06, 0.10),
            (False, True),
            ((0, 0.0), (5, 0.008)),
            (None, 30, 60),
            (None, 0.40),
        )
    ]


class Paths(NamedTuple):
    """A strategy's daily returns and the worst intraday return of each day (equal when unknown)."""

    daily: np.ndarray
    worst: np.ndarray

    def scaled(self, size: float) -> Paths:
        """The same paths at a fraction of the position."""
        return Paths(self.daily * size, self.worst * size)


def windows(values: np.ndarray, starts: np.ndarray, horizon: int) -> np.ndarray:
    """`values[start + h]` for each start and h < horizon, NaN past the end of the data."""
    padded = np.concatenate([values, np.full(horizon, np.nan)])
    return padded[starts[:, None] + np.arange(horizon)[None, :]]


def first_true(mask: np.ndarray) -> np.ndarray:
    """Index of the first True in each row, or the row length when there is none."""
    hit = mask.any(axis=1)
    return np.where(hit, mask.argmax(axis=1), mask.shape[1])


class Outcome(NamedTuple):
    """Per start: 1 pass, 0 fail, -1 open; and the day on which it was decided (or the horizon)."""

    result: np.ndarray
    days: np.ndarray


def realised_sigma(daily: np.ndarray) -> np.ndarray:
    """The 20-day realised volatility of daily returns as known at the start of each day."""
    return pd.Series(daily).rolling(SIGMA_DAYS).std(ddof=1).shift(1).to_numpy()


def sizer_scale(equity: np.ndarray, peak: np.ndarray, sigma: np.ndarray, spec: RuleSet) -> np.ndarray:
    """The floor-sizer's multiplier: distance to the floor over the initial distance, capped by volatility."""
    floor = (peak - spec.floor) if spec.trailing else (1.0 - spec.floor)
    scale = np.minimum(1.0, np.maximum(equity - floor, 0.0) / spec.floor)
    with np.errstate(divide="ignore", invalid="ignore"):
        by_vol = np.where(sigma > 0, spec.cap / (SIGMA_MULTIPLE * sigma), 1.0)
    return np.minimum(scale, np.minimum(by_vol, 1.0))


def guard_day(returns: np.ndarray, lows: np.ndarray, spec: RuleSet) -> tuple[np.ndarray, np.ndarray]:
    """The daily-guard: a day whose intraday loss reaches the trigger is flattened there."""
    hit = lows <= -GUARD_FRACTION * spec.cap
    returns = np.where(hit, -GUARD_FRACTION * spec.cap - GUARD_COST, returns)
    return returns, np.where(hit, returns, lows)


def layered_windows(
    paths: Paths, spec: RuleSet, starts: np.ndarray, horizon: int, layers: Layers
) -> tuple[np.ndarray, np.ndarray]:
    """Daily and worst-intraday windows after the sizer and the guard, day by day (vectorised over starts)."""
    daily, worst = windows(paths.daily, starts, horizon), windows(paths.worst, starts, horizon)
    sigma = windows(realised_sigma(paths.daily), starts, horizon)
    out_daily, out_worst = daily.copy(), worst.copy()
    equity, peak = np.ones(len(starts)), np.ones(len(starts))
    for day in range(horizon):
        scale = sizer_scale(equity, peak, sigma[:, day], spec) if layers.sizer else 1.0
        out_daily[:, day], out_worst[:, day] = daily[:, day] * scale, worst[:, day] * scale
        if layers.guard:
            out_daily[:, day], out_worst[:, day] = guard_day(out_daily[:, day], out_worst[:, day], spec)
        equity = equity * (1.0 + np.nan_to_num(out_daily[:, day]))
        peak = np.maximum(peak, equity)
    return out_daily, out_worst


def equity_and_fail(
    paths: Paths, spec: RuleSet, starts: np.ndarray, horizon: int, layers: Layers = NONE
) -> tuple:
    """Known-data mask, equity paths and the first day the cap or the floor is breached (or the horizon)."""
    if layers.sizer or layers.guard:
        daily, worst = layered_windows(paths, spec, starts, horizon, layers)
    else:
        daily, worst = windows(paths.daily, starts, horizon), windows(paths.worst, starts, horizon)
    known = ~np.isnan(daily)
    equity = np.exp(np.cumsum(np.log1p(np.nan_to_num(daily)), axis=1))
    peak = np.maximum.accumulate(equity, axis=1)
    floor = (peak - spec.floor) if spec.trailing else (1.0 - spec.floor)
    breach = known & ((worst <= -spec.cap) | (equity < floor))
    return daily, known, equity, first_true(breach)


def run_phase(
    paths: Paths, spec: RuleSet, target: float, starts: np.ndarray, layers: Layers = NONE
) -> Outcome:
    """One phase from each start: reach `target` before the cap, the floor or the clock."""
    daily, known, equity, fail_day = equity_and_fail(paths, spec, starts, HORIZON, layers)
    qualified = np.cumsum(known & (daily >= spec.qualifying[1]), axis=1) >= spec.qualifying[0]
    reached = known & (equity >= 1.0 + target) & qualified
    if spec.consistency is not None:
        reached &= np.maximum.accumulate(np.nan_to_num(daily), axis=1) <= spec.consistency * (equity - 1.0)
    if spec.time_limit is not None:
        fail_day = np.minimum(fail_day, spec.time_limit)
    pass_day, last_known = first_true(reached), known.sum(axis=1)
    result = np.where(pass_day < fail_day, 1, np.where(fail_day < last_known, 0, -1))
    days = np.where(result == 1, pass_day + 1, np.where(result == 0, fail_day + 1, last_known))
    return Outcome(result, days)


def run_evaluation(paths: Paths, spec: RuleSet, starts: np.ndarray, layers: Layers = NONE) -> Outcome:
    """All phases in turn; a later phase starts the day after the earlier one was passed."""
    result, days = np.full(len(starts), 1), np.zeros(len(starts), dtype=int)
    begin = starts.copy()
    for target in spec.phases:
        live = result == 1
        if not live.any():
            break
        phase = run_phase(paths, spec, target, begin[live], layers)
        result[live], days[live] = phase.result, days[live] + phase.days
        begin[live] = begin[live] + phase.days
    return Outcome(result, days)


def funded_year(
    paths: Paths, spec: RuleSet, starts: np.ndarray, layers: Layers = NONE
) -> tuple[np.ndarray, np.ndarray]:
    """From each funding day: does the account survive a year, and its monthly return meanwhile."""
    _daily, known, equity, breach_day = equity_and_fail(paths, spec, starts, FUNDED_DAYS, layers)
    complete = known.all(axis=1)
    survives = (breach_day >= FUNDED_DAYS) & complete
    stop = np.minimum(breach_day, FUNDED_DAYS - 1)
    final = equity[np.arange(len(starts)), stop]
    monthly = final ** (30.0 / np.maximum(stop + 1, 1)) - 1.0
    return survives[complete], monthly[complete]


class Score(NamedTuple):
    """One strategy at one size under one rule set."""

    rules: RuleSet
    p_pass: float
    median_days: float
    p_survive: float
    monthly: float
    decided: int


def score_rules(paths: Paths, spec: RuleSet, layers: Layers = NONE) -> Score | None:
    """The pre-registered figures for one rule set, or None when too few starts are decided."""
    starts = np.arange(0, len(paths.daily) - 1, EVERY)
    outcome = run_evaluation(paths, spec, starts, layers)
    decided = outcome.result >= 0
    if decided.sum() < MIN_DECIDED:
        return None
    passed = outcome.result == 1
    p_pass = float(passed.sum() / decided.sum())
    median_days = float(np.median(outcome.days[passed])) if passed.any() else math.nan
    survives, monthly = funded_year(paths, spec, starts[passed] + outcome.days[passed], layers)
    p_survive = float(survives.mean()) if survives.size else math.nan
    return Score(
        spec,
        p_pass,
        median_days,
        p_survive,
        float(np.median(monthly)) if monthly.size else math.nan,
        int(decided.sum()),
    )


class Summary(NamedTuple):
    """A strategy at one size across the family."""

    strategy: str
    size: float
    weak_pass: float
    median_days: float
    weak_survive: float
    monthly: float
    expected_value: float
    rule_sets: int


def summarise(strategy: str, size: float, scores: list[Score]) -> Summary:
    """The pre-registered summary: weak-quartile pass rate and survival, median days, rough value."""
    passes = np.array([s.p_pass for s in scores])
    survives = np.array([s.p_survive for s in scores if not math.isnan(s.p_survive)])
    days = np.array([s.median_days for s in scores if not math.isnan(s.median_days)])
    monthly = np.array([s.monthly for s in scores if not math.isnan(s.monthly)])
    weak_pass = float(np.percentile(passes, 25))
    weak_survive = float(np.percentile(survives, 25)) if survives.size else math.nan
    typical_monthly = float(np.median(monthly)) if monthly.size else 0.0
    months = 12.0 * (weak_survive if not math.isnan(weak_survive) else 0.0)
    value = weak_pass * typical_monthly * ACCOUNT * SPLIT * months - FEE
    return Summary(
        strategy,
        size,
        weak_pass,
        float(np.median(days)) if days.size else math.nan,
        weak_survive,
        typical_monthly,
        value,
        len(scores),
    )


def intraday_worst(store: Store, weights: dict[str, float], held: pd.Series) -> pd.Series:
    """Each day's worst intraday return of a basket held at `held` (a fraction of capital), from hourly
    bars."""
    paths = []
    for dataset, weight in weights.items():
        bars = store.read(dataset).sort_values(EVENT_TIME)
        close = bars.set_index(EVENT_TIME)["close"].astype(float)
        day = close.index.normalize()
        previous = close.groupby(day).last().shift(1)
        path = close / previous.reindex(day).to_numpy() - 1.0
        paths.append(weight * path.groupby(day).cummin())
    basket = pd.concat(paths, axis=1).dropna().sum(axis=1)
    worst = basket.groupby(basket.index.normalize()).min()
    return held * worst.reindex(held.index)


def strategy_paths(store: Store, returns: pd.DataFrame, held: dict[str, pd.Series]) -> dict[str, Paths]:
    """Daily and worst-intraday paths for every strategy (daily only where there is no hourly data)."""
    out = {}
    for name in STRATEGIES:
        daily = returns[name].to_numpy()
        worst = daily.copy()
        if name in HOURLY and name in held:
            intraday = intraday_worst(store, HOURLY[name], held[name].reindex(returns.index)).to_numpy()
            worst = np.where(np.isnan(intraday), daily, np.minimum(daily, intraday))
        out[name] = Paths(daily, worst)
    return out


def held_weights(
    btc: pd.DataFrame, eth: pd.DataFrame, series: dict[str, pd.DataFrame], costs: Costs
) -> dict[str, pd.Series]:
    """Each crypto strategy's held fraction of capital per day, from the same builders as its returns."""
    bars = btc.sort_values(EVENT_TIME).reset_index(drop=True)
    position = rules(bars["close"])[INCUMBENT].shift(1).fillna(0.0)
    position.index = pd.DatetimeIndex(bars[EVENT_TIME])
    legs = build_legs(btc, eth, series, costs)
    return {"incumbent": position, "shadow": legs[CANDIDATE].held, "dollar-weak": legs["dollar-weak"].held}


def family_table(summaries: list[Summary]) -> str:
    """The summary table for one cost level."""
    rows = [
        [
            s.strategy,
            s.size,
            s.weak_pass,
            s.median_days,
            s.weak_survive,
            s.monthly,
            s.expected_value,
            s.rule_sets,
        ]
        for s in summaries
    ]
    return markdown_table(
        [
            "strategy",
            "size",
            "P(pass), weak quartile",
            "median days to pass",
            "P(funded survives 1y), weak quartile",
            "typical monthly",
            f"rough value per attempt (USD, fee {FEE:,.0f})",
            "rule sets",
        ],
        rows,
    )


def best_by_size(summaries: list[Summary]) -> list[Summary]:
    """For each strategy, the size with the highest weak-quartile pass rate (the pre-registered pick)."""
    best: dict[str, Summary] = {}
    for s in summaries:
        if s.strategy not in best or s.weak_pass > best[s.strategy].weak_pass:
            best[s.strategy] = s
    return [best[name] for name in STRATEGIES if name in best]


def cost_sections(
    store: Store, inputs: tuple, label: str, costs: Costs, rule_sets: list[RuleSet]
) -> list[str]:
    """The two tables for one cost level."""
    returns = account_returns(*inputs, costs)
    returns = returns[returns.index >= START]
    paths = strategy_paths(store, returns, held_weights(*inputs[:3], costs))
    summaries, scores_by = [], {}
    for name in STRATEGIES:
        for size in SIZES:
            scores = [s for s in (score_rules(paths[name].scaled(size), r) for r in rule_sets) if s]
            if scores:
                summaries.append(summarise(name, size, scores))
                scores_by[(name, size)] = scores
    marker = " (decision level)" if label == DECISION_COSTS else ""
    picked = best_by_size(summaries)
    return [
        f"## {label} per side{marker}: the pre-registered size per strategy",
        family_table(picked),
        f"### {label} per side: which rule features bind (descriptive, added after the first run)",
        factor_section(picked, scores_by),
        f"### {label} per side: every size",
        family_table(summaries),
    ]


FACTORS = (
    ("time limit", "time_limit"),
    ("floor model", "trailing"),
    ("daily cap", "cap"),
    ("floor", "floor"),
)


def factor_rows(strategy: str, size: float, scores: list[Score]) -> list[list[object]]:
    """Mean pass and survival rates grouped by each rule feature (descriptive; added after the first run)."""
    rows: list[list[object]] = []
    for label, field in FACTORS:
        values = sorted({getattr(s.rules, field) for s in scores}, key=str)
        for value in values:
            group = [s for s in scores if getattr(s.rules, field) == value]
            survive = [s.p_survive for s in group if not math.isnan(s.p_survive)]
            shown = {"time_limit": lambda v: "none" if v is None else f"{v} days"}.get(field, str)(value)
            if field == "trailing":
                shown = "trailing" if value else "static"
            rows.append(
                [
                    strategy,
                    size,
                    label,
                    shown,
                    float(np.mean([s.p_pass for s in group])),
                    float(np.mean(survive)) if survive else math.nan,
                ]
            )
    return rows


def factor_section(picked: list[Summary], scores_by: dict[tuple[str, float], list[Score]]) -> str:
    """The factor breakdown for each strategy at its pre-registered size."""
    rows = [row for s in picked for row in factor_rows(s.strategy, s.size, scores_by[(s.strategy, s.size)])]
    return markdown_table(
        ["strategy", "size", "feature", "value", "mean P(pass)", "mean P(survive 1y)"], rows
    )


def prop_report(store: Store, _args: argparse.Namespace) -> str:
    """Every strategy, size and cost level through the family; the pre-registered scores."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    prices = {t: load_prices(store, t) for t in {t for rule in RULES.values() for t, _, _ in rule} | {CASH}}
    rule_sets = family()
    sections = [
        "# Challenge simulator: the strategies through the rule family",
        "Generated by `lab research prop`. Pre-registered in "
        f"`docs/research/preregistration-prop-simulator.md` before it was run. {len(rule_sets)} rule sets; "
        f"starts every {EVERY} days from {START:%Y-%m-%d} over the full stored history (the 2025+ data is "
        "spent for these strategies and is read here descriptively). "
        "Daily-cap breaches use the worst hourly point where hourly bars exist (BTC and ETH legs), the daily "
        "close otherwise (the ETF sleeves). A strategy is scored by its weak quartile across the family.",
    ]
    for label, costs in COST_LEVELS:
        sections += cost_sections(store, (btc, eth, series, prices), label, costs, rule_sets)
    sections.append(
        "Rough value per attempt: weak-quartile pass rate times the typical funded monthly return times "
        f"{ACCOUNT:,.0f} USD times the {SPLIT:.0%} split times twelve months scaled by the weak-quartile "
        "survival, minus the fee. It ignores firm execution and firm risk; it ranks designs, it does not "
        "forecast income."
    )
    return "\n\n".join(sections)


def decision_family() -> list[RuleSet]:
    """The owner's sub-family: no time limit and a static floor."""
    return [r for r in family() if r.time_limit is None and not r.trailing]


class LayerRow(NamedTuple):
    """One strategy and layer set on the whole family and on the decision sub-family."""

    strategy: str
    layers: str
    whole_pass: float
    whole_survive: float
    sub_pass: float
    sub_survive: float
    sub_days: float
    adopted: bool


def layer_rows(name: str, paths: Paths, whole: list[RuleSet], sub: list[RuleSet]) -> list[LayerRow]:
    """Baseline and each layer set for one strategy at its picked size; adoption is judged on the
    sub-family."""
    rows: list[LayerRow] = []
    base: Summary | None = None
    for layers in VARIANTS:
        on_whole = [s for s in (score_rules(paths, r, layers) for r in whole) if s]
        on_sub = [s for s in (score_rules(paths, r, layers) for r in sub) if s]
        if not on_whole or not on_sub:
            continue
        whole_summary, sub_summary = (
            summarise(name, PICKED[name], on_whole),
            summarise(name, PICKED[name], on_sub),
        )
        base = base or sub_summary
        survives = not math.isnan(sub_summary.weak_survive) and (
            math.isnan(base.weak_survive) or sub_summary.weak_survive > base.weak_survive
        )
        adopted = layers != NONE and survives and sub_summary.weak_pass >= base.weak_pass - 0.02
        rows.append(
            LayerRow(
                name,
                layers.label,
                whole_summary.weak_pass,
                whole_summary.weak_survive,
                sub_summary.weak_pass,
                sub_summary.weak_survive,
                sub_summary.median_days,
                adopted,
            )
        )
    return rows


def layer_table(rows: list[LayerRow]) -> str:
    """The P2 table for one cost level."""
    return markdown_table(
        [
            "strategy",
            "layers",
            "whole family: P(pass) weak quartile",
            "whole family: P(survive 1y) weak quartile",
            "decision sub-family: P(pass) weak quartile",
            "decision sub-family: P(survive 1y) weak quartile",
            "sub-family: median days",
            "adopted",
        ],
        [list(r) for r in rows],
    )


def prop_layers_report(store: Store, _args: argparse.Namespace) -> str:
    """The floor-sizer and daily-guard on every strategy at its picked size; the pre-registered decision."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    prices = {t: load_prices(store, t) for t in {t for rule in RULES.values() for t, _, _ in rule} | {CASH}}
    whole, sub = family(), decision_family()
    sections = [
        "# Prop layers: the floor-sizer and the daily-guard through the rule family",
        "Generated by `lab research prop-layers`. Pre-registered in "
        "`docs/research/preregistration-prop-layers.md` before it was run. Each strategy at the size the "
        f"first run picked; the decision is made on the {len(sub)} no-clock, static-floor cells (the owner's "
        f"decision) and the whole family of {len(whole)} is shown beside it. A layer is adopted if the "
        "sub-family's weak-quartile funded survival rises and its weak-quartile pass rate falls by at most "
        "0.02. Same data, starts and intraday treatment as the first run.",
    ]
    for label, costs in COST_LEVELS:
        returns = account_returns(btc, eth, series, prices, costs)
        returns = returns[returns.index >= START]
        paths = strategy_paths(store, returns, held_weights(btc, eth, series, costs))
        rows = [
            row
            for name in STRATEGIES
            for row in layer_rows(name, paths[name].scaled(PICKED[name]), whole, sub)
        ]
        marker = " (decision level)" if label == DECISION_COSTS else ""
        sections += [f"## {label} per side{marker}", layer_table(rows)]
    return "\n\n".join(sections)
