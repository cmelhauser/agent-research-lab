"""The challenge simulator: a strategy's returns run through a family of prop-firm rule sets.

Pre-registered in docs/research/preregistration-prop-simulator.md (P1) and -prop-layers.md (P2); corrected on
2026-10-19 after the adversarial review (docs/research/assumptions-register.md, section 9): every crypto
strategy now carries an hourly path built from its per-coin held weights and the coins' hourly lows and
closes; the daily cap and the floor are tested on the lows against the phase's starting balance; the guard
is an hourly check whose flatten fills at the next hourly close (the realistic bound) or at the trigger (an
ideal resting stop, the optimistic bound); funding is charged in the pass path; the pass rate is the share of
all full-window starts that pass within a year, with the stuck share reported; the funded year takes monthly
payouts. It is a harness, not a strategy: it adds no trials.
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
from lab.errors import LabError
from lab.research.classical import CANDIDATE as INCUMBENT
from lab.research.classical import DAILY, rules
from lab.research.diversifiers import CASH, RULES, load_prices
from lab.research.ensemble import flag_leg, known_indicator
from lab.research.ensemble_two import FILTERS, below_average
from lab.research.hypothetical import CRYPTO, HOLD, account_returns
from lab.research.improve import run_leg
from lab.research.portfolio import ETH_DAILY, ensemble_rule
from lab.research.report import markdown_table

COINS = ("BTC-USD", "ETH-USD")
HOURLY_BARS = {"BTC-USD": "coinbase/candles/BTC-USD/3600", "ETH-USD": "binance/spot/klines/ETHUSDT/1h"}
FUNDING = {"BTC-USD": "binance/um/funding/BTCUSDT", "ETH-USD": "binance/um/funding/ETHUSDT"}
STRATEGIES = ("incumbent", "shadow", "dollar-weak", CRYPTO, HOLD[0])
SIZES = (0.25, 0.5, 0.75, 1.0)
COST_LEVELS = (("10 bps", Costs(5.0, 5.0)), ("30 bps", Costs(20.0, 10.0)), ("60 bps", Costs(50.0, 10.0)))
DECISION_COSTS = "30 bps"
START = pd.Timestamp("2019-06-01", tz="UTC")
HOURS, EVERY, HORIZON, FUNDED_DAYS, YEAR, MIN_STARTS = 24, 14, 400, 365, 365, 20
FEE, ACCOUNT, SPLIT = 800.0, 100_000.0, 0.8
SIGMA_DAYS, SIGMA_MULTIPLE, GUARD_FRACTION = 20, 3.0, 0.6
PAYOUT_EVERY = 30
# The size each strategy was given by the first (uncorrected) run; the corrected run re-picks by its own rule.
PICKED = {"incumbent": 0.5, "shadow": 1.0, "dollar-weak": 0.75, CRYPTO: 0.75, HOLD[0]: 0.75}


class Layers(NamedTuple):
    """Which execution layers are applied, and how the guard's flatten is assumed to fill."""

    sizer: bool = False
    guard: bool = False
    stop: bool = False  # True: an ideal resting stop fills at the trigger (optimistic); False: hourly check
    press: float = 0.0  # extra size while ahead: the position is multiplied by 1 + press (P8; 0 = off)
    press_after: float = 0.02  # ... on days when equity is at least this far above the phase's start

    @property
    def label(self) -> str:
        """A short name for tables."""
        if not self.sizer and not self.guard and not self.press:
            return "baseline"
        parts = [p for p, on in (("floor-sizer", self.sizer), ("daily-guard", self.guard)) if on]
        if self.press:
            parts.append(f"press +{self.press:.0%} after {self.press_after:.0%}")
        fill = "" if not self.guard else " (stop fill)" if self.stop else " (hourly fill)"
        return " + ".join(parts) + fill


NONE = Layers()
VARIANTS = (NONE, Layers(sizer=True), Layers(guard=True), Layers(True, True), Layers(True, True, True))
BOTH = Layers(True, True)


class RuleSet(NamedTuple):
    """One shape of evaluation."""

    phases: tuple[float, ...]
    cap: float
    floor: float
    trailing: bool
    qualifying: tuple[int, float]
    time_limit: int | None
    consistency: float | None
    payout_cap: float | None = None  # largest payout as a fraction of the starting balance (funded stage)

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


def decision_family() -> list[RuleSet]:
    """The owner's sub-family: no time limit and a static floor."""
    return [r for r in family() if r.time_limit is None and not r.trailing]


class Paths(NamedTuple):
    """A strategy's daily returns, its hourly basket paths and its funding, all per calendar day.

    `closes` and `lows` are (days x 24) returns relative to the previous day's close, built from the
    coins' hourly closes and lows weighted by the strategy's held fraction in each coin; NaN where no
    hourly bar exists. `funding` is the day's funding paid (a fraction of capital; longs pay positive
    rates). `per_side` is the cost of one fill, used for the guard's flatten and re-entry.
    """

    daily: np.ndarray
    closes: np.ndarray
    lows: np.ndarray
    funding: np.ndarray
    per_side: float = 0.001

    @classmethod
    def from_daily(cls, daily, worst=None, funding=None, per_side: float = 0.001) -> Paths:
        """Paths with no intraday detail: every hour sits at the day's worst (or close) until the close."""
        daily = np.asarray(daily, float)
        worst = daily if worst is None else np.asarray(worst, float)
        lows = np.repeat(worst[:, None], HOURS, axis=1)
        closes = np.repeat(worst[:, None], HOURS, axis=1)
        closes[:, -1] = daily
        fund = np.zeros_like(daily) if funding is None else np.asarray(funding, float)
        return cls(daily, closes, lows, fund, per_side)

    def scaled(self, size: float) -> Paths:
        """The same paths at a fraction of the position (funding scales with the position)."""
        return Paths(
            self.daily * size, self.closes * size, self.lows * size, self.funding * size, self.per_side
        )

    def window(self, keep: np.ndarray) -> Paths:
        """The days selected by a boolean mask."""
        return Paths(self.daily[keep], self.closes[keep], self.lows[keep], self.funding[keep], self.per_side)


def windows(values: np.ndarray, starts: np.ndarray, horizon: int) -> np.ndarray:
    """`values[start + h]` for each start and h < horizon, NaN past the end of the data."""
    pad = np.full((horizon, *values.shape[1:]), np.nan)
    padded = np.concatenate([values, pad])
    return padded[starts[:, None] + np.arange(horizon)[None, :]]


def first_true(mask: np.ndarray) -> np.ndarray:
    """Index of the first True in each row, or the row length when there is none."""
    hit = mask.any(axis=1)
    return np.where(hit, mask.argmax(axis=1), mask.shape[1])


def realised_sigma(daily: np.ndarray) -> np.ndarray:
    """The 20-day realised volatility of daily returns as known at the start of each day."""
    return pd.Series(daily).rolling(SIGMA_DAYS).std(ddof=1).shift(1).to_numpy()


def sizer_scale(equity: np.ndarray, floor: np.ndarray, sigma: np.ndarray, spec: RuleSet) -> np.ndarray:
    """The floor-sizer's multiplier: distance to the floor over the initial distance, capped by volatility."""
    scale = np.minimum(1.0, np.maximum(equity - floor, 0.0) / spec.floor)
    with np.errstate(divide="ignore", invalid="ignore"):
        by_vol = np.where(sigma > 0, spec.cap / (SIGMA_MULTIPLE * sigma), 1.0)
    return np.minimum(scale, np.minimum(by_vol, 1.0))


class Day(NamedTuple):
    """One day's result for every start: the return applied and the worst intraday return."""

    returns: np.ndarray
    worst: np.ndarray


def row_min(values: np.ndarray) -> np.ndarray:
    """The smallest finite value in each row (NaN for a row with none), without NaN warnings."""
    filled = np.where(np.isnan(values), np.inf, values).min(axis=1)
    return np.where(np.isinf(filled), np.nan, filled)


def guard_fill(lows: np.ndarray, closes: np.ndarray, trigger: np.ndarray, stop: bool) -> tuple:
    """Where the day's lows cross the trigger: whether, the fill return and the worst point before it."""
    crossing = lows <= trigger[:, None]
    hit = crossing.any(axis=1)
    hour = np.where(hit, crossing.argmax(axis=1), HOURS - 1)
    rows = np.arange(len(lows))
    at_close = np.where(np.isnan(closes[rows, hour]), lows[rows, hour], closes[rows, hour])
    fill = trigger if stop else at_close
    before = np.where(np.arange(HOURS)[None, :] <= hour[:, None], lows, np.nan)
    return hit, fill, row_min(before)


def day_result(raw: tuple, scale: np.ndarray, cap_r: np.ndarray, layers: Layers, per_side: float) -> Day:
    """Apply the sizer's scale, funding and the guard to one day's raw paths (vectorised over starts)."""
    daily, closes, lows, funding = (p * scale[:, None] if p.ndim == 2 else p * scale for p in raw)
    returns = daily - funding
    worst = np.where(np.isnan(lows).all(axis=1), daily, row_min(lows))
    worst = np.fmin(
        worst, returns
    )  # the close counts too: a loss only in the ETF part or in costs has no hourly low
    if layers.guard:
        hit, fill, before = guard_fill(lows, closes, -GUARD_FRACTION * cap_r, layers.stop)
        hit &= ~np.isnan(daily)
        flatten_cost = 2.0 * per_side * scale  # the flatten, and the re-entry the next day
        returns = np.where(hit, fill - flatten_cost - funding, returns)
        worst = np.where(hit, np.minimum(before, fill), worst)
    return Day(returns, worst)


class Phase(NamedTuple):
    """A phase's simulated paths for every start: returns applied, equity after each day, breaches."""

    returns: np.ndarray
    equity: np.ndarray
    breach: np.ndarray
    known: np.ndarray


def take_payouts(equity: np.ndarray, paid: np.ndarray, spec: RuleSet) -> tuple[np.ndarray, np.ndarray]:
    """Pay out the profit above the starting balance (capped where the firm caps it)."""
    payout = np.maximum(equity - 1.0, 0.0)
    if spec.payout_cap is not None:
        payout = np.minimum(payout, spec.payout_cap)
    return equity - payout, paid + payout


class State(NamedTuple):
    """Equity, running peak and payouts taken, per start."""

    equity: np.ndarray
    peak: np.ndarray
    paid: np.ndarray


class Context(NamedTuple):
    """What every day of a simulation shares."""

    spec: RuleSet
    layers: Layers
    per_side: float
    out: Phase


def step(state: State, columns: list, ctx: Context, h: int, pay: bool) -> State:
    """One day for every start: size, apply, test the cap and floor on the lows, pay out, update the peak."""
    spec, equity = ctx.spec, state.equity
    floor = (state.peak - spec.floor) if spec.trailing else np.full(len(equity), 1.0 - spec.floor)
    scale = sizer_scale(equity, floor, columns[4], spec) if ctx.layers.sizer else np.ones(len(equity))
    if ctx.layers.press:
        scale = scale * np.where(equity >= 1.0 + ctx.layers.press_after, 1.0 + ctx.layers.press, 1.0)
    day = day_result(tuple(columns[:4]), scale, spec.cap / equity, ctx.layers, ctx.per_side)
    loss = equity * np.nan_to_num(day.worst)
    ctx.out.breach[:, h] = (loss <= -spec.cap) | (equity + loss < floor)
    equity = equity * (1.0 + np.nan_to_num(day.returns))
    ctx.out.returns[:, h], ctx.out.equity[:, h] = day.returns, equity
    if pay:  # a breached account is closed: it pays nothing from the breach on
        alive = ~ctx.out.breach[:, : h + 1].any(axis=1)
        after, paid_after = take_payouts(equity, state.paid, spec)
        equity, paid = np.where(alive, after, equity), np.where(alive, paid_after, state.paid)
    else:
        paid = state.paid
    return State(equity, np.maximum(state.peak, equity), paid)


def simulate(
    paths: Paths, spec: RuleSet, starts: np.ndarray, layers: Layers, funded: bool = False
) -> tuple[Phase, np.ndarray]:
    """Day by day from each start (phase balance 1.0): returns applied, equity, cap and floor breaches on the
    lows. In the funded stage (`funded`) the horizon is a year and profit above the start is paid out every
    PAYOUT_EVERY days; otherwise the horizon is HORIZON days."""
    horizon = FUNDED_DAYS if funded else HORIZON
    series = (paths.daily, paths.closes, paths.lows, paths.funding, realised_sigma(paths.daily))
    arrays = [windows(a, starts, horizon) for a in series]
    n = len(starts)
    out = Phase(
        np.full((n, horizon), np.nan),
        np.ones((n, horizon)),
        np.zeros((n, horizon), bool),
        ~np.isnan(arrays[0]),
    )
    ctx = Context(spec, layers, paths.per_side, out)
    state = State(np.ones(n), np.ones(n), np.zeros(n))
    for h in range(horizon):
        state = step(state, [a[:, h] for a in arrays], ctx, h, funded and (h + 1) % PAYOUT_EVERY == 0)
    return out, state.paid


class Outcome(NamedTuple):
    """Per start: 1 pass, 0 fail, -1 open; and the day on which it was decided (or the days known)."""

    result: np.ndarray
    days: np.ndarray


def reached_target(phase: Phase, spec: RuleSet, target: float) -> np.ndarray:
    """Days on which the target is reached with the qualifying days and consistency cap satisfied."""
    known, equity, returns = phase.known, phase.equity, np.nan_to_num(phase.returns)
    previous = np.concatenate([np.ones((equity.shape[0], 1)), equity[:, :-1]], axis=1)
    qualified = np.cumsum(known & (previous * returns >= spec.qualifying[1]), axis=1) >= spec.qualifying[0]
    reached = known & (equity >= 1.0 + target) & qualified
    if spec.consistency is not None:
        best = np.maximum.accumulate(previous * returns, axis=1)
        reached &= best <= spec.consistency * (equity - 1.0)
    return reached


def run_phase(
    paths: Paths, spec: RuleSet, target: float, starts: np.ndarray, layers: Layers = NONE
) -> Outcome:
    """One phase from each start: reach `target` before the cap, the floor or the clock."""
    phase, _ = simulate(paths, spec, starts, layers)
    fail_day = first_true(phase.breach & phase.known)
    if spec.time_limit is not None:
        fail_day = np.minimum(fail_day, spec.time_limit)
    pass_day, last_known = first_true(reached_target(phase, spec, target)), phase.known.sum(axis=1)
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


def funded_year(paths: Paths, spec: RuleSet, starts: np.ndarray, layers: Layers = NONE) -> tuple:
    """From each funding day: survives the year (no breach), and the payouts taken as a fraction of the
    balance; only starts with a complete year count."""
    phase, paid = simulate(paths, spec, starts, layers, funded=True)
    complete = phase.known.all(axis=1)
    survives = (first_true(phase.breach) >= FUNDED_DAYS) & complete
    return survives[complete], paid[complete]


class Score(NamedTuple):
    """One strategy at one size under one rule set."""

    rules: RuleSet
    p_pass: float  # share of full-window starts that pass within a year
    stuck: float  # share of full-window starts neither passed nor failed within a year
    p_pass_decided: float  # the first run's metric: passes over decided starts
    median_days: float
    p_survive: float
    income: (
        float  # mean payouts until a breach in a funded year, as a fraction of the balance (before the split)
    )
    starts: int


def score_rules(paths: Paths, spec: RuleSet, layers: Layers = NONE) -> Score | None:
    """The figures for one rule set, or None when fewer than MIN_STARTS starts have a full year of data."""
    starts = np.arange(0, max(len(paths.daily) - YEAR, 0), EVERY)
    if len(starts) < MIN_STARTS:
        return None
    outcome = run_evaluation(paths, spec, starts, layers)
    passed = (outcome.result == 1) & (outcome.days <= YEAR)
    failed = (outcome.result == 0) & (outcome.days <= YEAR)
    decided = outcome.result >= 0
    survives, paid = funded_year(paths, spec, starts[passed] + outcome.days[passed], layers)
    return Score(
        spec,
        float(passed.mean()),
        float((~passed & ~failed).mean()),
        float((outcome.result == 1).sum() / decided.sum()) if decided.any() else math.nan,
        float(np.median(outcome.days[passed])) if passed.any() else math.nan,
        float(survives.mean()) if survives.size else math.nan,
        float(np.mean(paid)) if paid.size else math.nan,
        len(starts),
    )


class Summary(NamedTuple):
    """A strategy at one size across a family of rule sets."""

    strategy: str
    size: float
    weak_pass: float
    weak_stuck: float
    median_days: float
    weak_survive: float
    income: float
    expected_value: float
    rule_sets: int


def quantile(values: list[float], q: float) -> float:
    """A percentile over the finite values, or NaN when there are none."""
    finite = np.array([v for v in values if not math.isnan(v)])
    return float(np.percentile(finite, q)) if finite.size else math.nan


def summarise(strategy: str, size: float, scores: list[Score]) -> Summary:
    """Weak-quartile pass (within a year) and survival, the worse-quartile stuck share, median days,
    typical funded income and a rough value per attempt."""
    weak_pass = quantile([s.p_pass for s in scores], 25)
    weak_survive = quantile([s.p_survive for s in scores], 25)
    income = quantile([s.income for s in scores], 50)
    # Per attempt start in each cell: P(pass) x mean payouts until breach (survival is inside it), then the
    # weak quartile across cells, so the inputs are not picked independently from different cells.
    per_start = quantile([s.p_pass * s.income for s in scores if not math.isnan(s.income)], 25)
    value = (0.0 if math.isnan(per_start) else per_start) * ACCOUNT * SPLIT - FEE
    return Summary(
        strategy,
        size,
        weak_pass,
        quantile([s.stuck for s in scores], 75),
        quantile([s.median_days for s in scores], 50),
        weak_survive,
        income,
        value,
        len(scores),
    )


def hourly_matrix(store: Store, dataset: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Per day, the 24 hourly close and low returns relative to the previous day's last close."""
    bars = store.read(dataset).sort_values(EVENT_TIME).reset_index(drop=True)
    stamp = pd.to_datetime(bars[EVENT_TIME])
    day = stamp.dt.normalize()
    close = bars["close"].astype(float)
    last_by_day = close.groupby(day).last()
    previous = last_by_day.shift(1).reindex(day).to_numpy()
    frame = pd.DataFrame(
        {
            "day": day,
            "hour": stamp.dt.hour,
            "close": close.to_numpy() / previous - 1.0,
            "low": bars["low"].astype(float).to_numpy() / previous - 1.0,
        }
    )
    closes = frame.pivot_table(index="day", columns="hour", values="close").reindex(columns=range(HOURS))
    lows = frame.pivot_table(index="day", columns="hour", values="low").reindex(columns=range(HOURS))
    return closes, lows


def daily_funding(store: Store, dataset: str) -> pd.Series:
    """Funding paid during each UTC day by a long position: the sum of that day's rates."""
    frame = store.read(dataset).sort_values(EVENT_TIME)
    day = pd.to_datetime(frame[EVENT_TIME]).dt.normalize()
    return frame["funding_rate"].astype(float).groupby(day).sum()


def coin_held(btc: pd.DataFrame, eth: pd.DataFrame, series: dict, costs: Costs) -> dict:
    """Each strategy's held fraction of capital in each coin, from the same builders as its returns."""
    bars = btc.sort_values(EVENT_TIME).reset_index(drop=True)
    position = rules(bars["close"])[INCUMBENT].shift(1).fillna(0.0)
    position.index = pd.DatetimeIndex(bars[EVENT_TIME])
    frames = {"BTC-USD": btc, "ETH-USD": eth}
    dataset, window = FILTERS["dollar-weak"]
    ordered, flag = series[dataset].sort_values(EVENT_TIME), below_average(series[dataset], window)

    def known(dates: pd.DatetimeIndex) -> pd.Series:
        """The filter's flag known on each date."""
        return known_indicator(dates, ordered, flag)

    held = {
        "incumbent": {"BTC-USD": position},
        "shadow": {c: 0.5 * run_leg(frames[c], ensemble_rule, costs).held for c in COINS},
        "dollar-weak": {c: 0.5 * flag_leg(frames[c], known, costs).held for c in COINS},
    }
    zero = pd.Series(0.0, index=position.index)
    held[CRYPTO] = {
        c: sum(coins.get(c, zero).reindex(position.index).fillna(0.0) for coins in held.values()) / 3
        for c in COINS
    }
    held[HOLD[0]] = {"BTC-USD": pd.Series(1.0, index=position.index)}
    return held


def basket(held: dict[str, pd.Series], index: pd.Index, hourly: dict, funding: dict) -> tuple:
    """One strategy's hourly closes and lows and daily funding, summed over its coins by held weight."""
    closes, lows, fund = np.zeros((len(index), HOURS)), np.zeros((len(index), HOURS)), np.zeros(len(index))
    any_data = np.zeros(len(index), bool)
    for coin, weight in held.items():
        w = weight.reindex(index).fillna(0.0).to_numpy()
        c, lo = (m.reindex(index).to_numpy() for m in hourly[coin])
        any_data |= ~np.isnan(c).all(axis=1)
        closes += w[:, None] * np.nan_to_num(c)
        lows += w[:, None] * np.nan_to_num(lo)
        fund += w * funding[coin]
    closes[~any_data], lows[~any_data] = np.nan, np.nan
    return closes, lows, fund


def build_paths(store: Store, returns: pd.DataFrame, held: dict, per_side: float) -> dict[str, Paths]:
    """Every strategy's Paths on the returns' calendar days (hourly detail where the coins have bars)."""
    index = returns.index
    hourly = {c: hourly_matrix(store, d) for c, d in HOURLY_BARS.items()}
    funding = {c: daily_funding(store, d).reindex(index).fillna(0.0).to_numpy() for c, d in FUNDING.items()}
    out = {}
    for name in STRATEGIES:
        closes, lows, fund = basket(held[name], index, hourly, funding)
        out[name] = Paths(returns[name].to_numpy(), closes, lows, fund, per_side)
    return out


def strategy_paths(store: Store, inputs: tuple, costs: Costs) -> dict[str, Paths]:
    """Returns at `costs` and the per-coin held weights, combined into Paths for every strategy."""
    btc, eth, series, prices = inputs
    returns = account_returns(btc, eth, series, prices, costs)
    returns = returns[returns.index >= START]
    return build_paths(store, returns, coin_held(btc, eth, series, costs), costs.per_side)


def load_inputs(store: Store) -> tuple:
    """Bars, filter series and ETF prices, as every report needs them."""
    btc, eth = store.read(DAILY), store.read(ETH_DAILY)
    for frame in (btc, eth):
        frame[EVENT_TIME] = pd.to_datetime(frame[EVENT_TIME])
    series = {dataset: store.read(dataset) for dataset, _ in FILTERS.values()}
    prices = {t: load_prices(store, t) for t in {t for rule in RULES.values() for t, _, _ in rule} | {CASH}}
    return btc, eth, series, prices


def check_paths(paths: Paths, name: str) -> None:
    """Refuse to score a crypto strategy whose hourly path is missing on every day."""
    if np.isnan(paths.lows).all():
        raise LabError(
            f"{name} has no hourly path; the corrected simulator refuses to score it on closes alone"
        )


COLUMNS = [
    "strategy",
    "size",
    "P(pass within a year), weak quartile",
    "stuck share, worse quartile",
    "median days to pass",
    "P(funded survives 1y), weak quartile",
    "funded income, fraction of balance",
    f"rough value per attempt (USD, fee {FEE:,.0f})",
    "rule sets",
]


def family_table(summaries: list[Summary]) -> str:
    """The summary table for one cost level."""
    return markdown_table(COLUMNS, [list(s) for s in summaries])


def best_by_size(summaries: list[Summary]) -> list[Summary]:
    """For each strategy, the size with the highest weak-quartile pass rate (ties to the smaller size)."""
    best: dict[str, Summary] = {}
    for s in sorted(summaries, key=lambda s: s.size):
        if s.strategy not in best or s.weak_pass > best[s.strategy].weak_pass:
            best[s.strategy] = s
    return [best[name] for name in STRATEGIES if name in best]


def cost_sections(
    store: Store, inputs: tuple, label: str, costs: Costs, rule_sets: list[RuleSet]
) -> list[str]:
    """The tables for one cost level."""
    paths = strategy_paths(store, inputs, costs)
    summaries, scores_by = [], {}
    for name in STRATEGIES:
        check_paths(paths[name], name)
        for size in SIZES:
            scores = [s for s in (score_rules(paths[name].scaled(size), r) for r in rule_sets) if s]
            if scores:
                summaries.append(summarise(name, size, scores))
                scores_by[(name, size)] = scores
    marker = " (decision level)" if label == DECISION_COSTS else ""
    picked = best_by_size(summaries)
    return [
        f"## {label} per side{marker}: the size with the best weak-quartile pass rate per strategy",
        family_table(picked),
        f"### {label} per side: which rule features bind (descriptive)",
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
    """Mean pass and survival rates grouped by each rule feature."""
    rows: list[list[object]] = []
    for label, field in FACTORS:
        for value in sorted({getattr(s.rules, field) for s in scores}, key=str):
            group = [s for s in scores if getattr(s.rules, field) == value]
            shown = {"time_limit": lambda v: "none" if v is None else f"{v} days"}.get(field, str)(value)
            if field == "trailing":
                shown = "trailing" if value else "static"
            survive = [s.p_survive for s in group if not math.isnan(s.p_survive)]
            mean_pass = float(np.mean([s.p_pass for s in group]))
            rows.append(
                [strategy, size, label, shown, mean_pass, float(np.mean(survive)) if survive else math.nan]
            )
    return rows


def factor_section(picked: list[Summary], scores_by: dict[tuple[str, float], list[Score]]) -> str:
    """The factor breakdown for each strategy at its picked size."""
    rows = [row for s in picked for row in factor_rows(s.strategy, s.size, scores_by[(s.strategy, s.size)])]
    return markdown_table(
        ["strategy", "size", "feature", "value", "mean P(pass)", "mean P(survive 1y)"], rows
    )


def prop_report(store: Store, _args: argparse.Namespace) -> str:
    """Every strategy, size and cost level through the family (corrected simulator)."""
    inputs, rule_sets = load_inputs(store), family()
    sections = [
        "# Challenge simulator: the strategies through the rule family",
        "Generated by `lab research prop`. Pre-registered in "
        "`docs/research/preregistration-prop-simulator.md`; "
        "corrected 2026-10-19 after the adversarial review (`docs/research/assumptions-register.md`, "
        "section 9): "
        "hourly lows and closes for every crypto strategy from its per-coin held weights, cap and "
        "floor tested "
        "on the lows against the phase's starting balance, Binance funding charged, pass rate as the "
        "share of "
        f"all full-window starts that pass within a year (starts every {EVERY} days from {START:%Y-%m-%d}), "
        "the stuck share reported, and monthly payouts in the funded year. The 2025+ data is spent for these "
        "strategies and is read here descriptively. A strategy is scored by its weak quartile across "
        "the family.",
    ]
    for label, costs in COST_LEVELS:
        sections += cost_sections(store, inputs, label, costs, rule_sets)
    sections.append(
        "Rough value per attempt: weak-quartile pass rate x weak-quartile survival x median funded income x "
        f"{ACCOUNT:,.0f} USD x the {SPLIT:.0%} split, minus the fee. It ignores firm execution and "
        "firm risk; it "
        "ranks designs, it does not forecast income."
    )
    return "\n\n".join(sections)


class LayerRow(NamedTuple):
    """One strategy and layer set on the whole family and on the decision sub-family."""

    strategy: str
    layers: str
    whole_pass: float
    whole_survive: float
    sub_pass: float
    sub_stuck: float
    sub_survive: float
    sub_days: float
    adopted: bool


def adopted(layers: Layers, base: Summary, candidate: Summary) -> bool:
    """The pre-registered rule, judged on the realistic (hourly) fill only."""
    if layers == NONE or layers.stop or math.isnan(candidate.weak_survive):
        return False
    better = math.isnan(base.weak_survive) or candidate.weak_survive > base.weak_survive
    return better and candidate.weak_pass >= base.weak_pass - 0.02


def layer_rows(name: str, paths: Paths, whole: list[RuleSet], sub: list[RuleSet]) -> list[LayerRow]:
    """Baseline and each layer set for one strategy at its picked size; adoption is judged on the
    sub-family with the hourly (realistic) guard fill."""
    rows: list[LayerRow] = []
    base: Summary | None = None
    for layers in VARIANTS:
        on_whole = [s for s in (score_rules(paths, r, layers) for r in whole) if s]
        on_sub = [s for s in (score_rules(paths, r, layers) for r in sub) if s]
        if not on_whole or not on_sub:
            continue
        whole_summary = summarise(name, PICKED[name], on_whole)
        sub_summary = summarise(name, PICKED[name], on_sub)
        base = base or sub_summary
        rows.append(
            LayerRow(
                name,
                layers.label,
                whole_summary.weak_pass,
                whole_summary.weak_survive,
                sub_summary.weak_pass,
                sub_summary.weak_stuck,
                sub_summary.weak_survive,
                sub_summary.median_days,
                adopted(layers, base, sub_summary),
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
            "sub-family: stuck share, worse quartile",
            "decision sub-family: P(survive 1y) weak quartile",
            "sub-family: median days",
            "adopted",
        ],
        [list(r) for r in rows],
    )


def prop_layers_report(store: Store, _args: argparse.Namespace) -> str:
    """The floor-sizer and daily-guard on every strategy at its picked size (corrected simulator)."""
    inputs, whole, sub = load_inputs(store), family(), decision_family()
    sections = [
        "# Prop layers: the floor-sizer and the daily-guard through the rule family",
        "Generated by `lab research prop-layers`. Pre-registered in "
        "`docs/research/preregistration-prop-layers.md`; "
        "corrected 2026-10-19 (`docs/research/assumptions-register.md`, section 9). The guard is shown with "
        "two fills: at the next hourly close after the lows cross the trigger (realistic; decides) "
        "and at the "
        "trigger itself (an ideal resting stop; informational). A layer is adopted if the sub-family's "
        "weak-quartile funded survival rises and its weak-quartile pass rate (within a year, all "
        "starts) falls "
        f"by at most 0.02. {len(sub)} decision cells of {len(whole)}.",
    ]
    for label, costs in COST_LEVELS:
        paths = strategy_paths(store, inputs, costs)
        rows = []
        for name in STRATEGIES:
            check_paths(paths[name], name)
            rows += layer_rows(name, paths[name].scaled(PICKED[name]), whole, sub)
        marker = " (decision level)" if label == DECISION_COSTS else ""
        sections += [f"## {label} per side{marker}", layer_table(rows)]
    return "\n\n".join(sections)
