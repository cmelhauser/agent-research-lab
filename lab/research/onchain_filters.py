"""On-chain data as filters on the trend rule: 13 variants (trials 145 to 157).

Pre-registered in docs/research/preregistration-onchain-filters.md before any filter was run. Each variant is
the unfiltered averaged-trend-times-volatility-target rule on BTC daily bars, taken flat on days when a lagged
CoinMetrics on-chain feature is extreme. Evaluation window 2018-03-01 to 2024-12-31; data before the holdout
only. The bar, the base and the row are those of the perpetual-market study (`derivs_filters`).
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

from lab.backtest.metrics import sharpe
from lab.data.store import AVAILABLE_AT, Store
from lab.features.onchain import ONCHAIN
from lab.features.scoring import rolling_z
from lab.research.derivs_filters import (
    MIN_DSR,
    MIN_GAIN,
    MIN_P_BETTER,
    Row,
    Variant,
    row_of,
    run_variant,
)
from lab.research.ict_revisit import coin_bars, effective_count, mean_correlation
from lab.research.report import markdown_table
from lab.research.split import training

START = pd.Timestamp("2018-03-01", tz="UTC")
FIRST_TRIAL = 145
Z_WINDOW, Z_MIN, Z_CUT = 90, 60, 2.0
PCT_WINDOW, PCT_MIN, PCT_CUT = 730, 365, 0.90
CHANGE_DAYS = 30


def variants() -> list[Variant]:
    """The 13 variants in the pre-registered order."""
    plan = (
        ("MVRV hot", "mvrv", 1, ("daily", "weekly")),
        ("MVRV top decile", "mvrv_pct", 1, ("daily",)),
        ("exchange inflow surge", "netflow", 1, ("daily", "weekly")),
        ("exchange supply rising", "supply", 1, ("daily", "weekly")),
        ("activity collapse", "active", -1, ("daily", "weekly")),
        ("hash-rate drop", "hash", -1, ("daily", "weekly")),
        ("fee spike", "fees", 1, ("daily", "weekly")),
    )
    return [
        Variant(f"BTC {label} ({horizon})", feature, side, horizon, "BTC")
        for label, feature, side, horizons in plan
        for horizon in horizons
    ]


def raw_daily(store: Store, cut=training) -> pd.DataFrame:
    """The on-chain features per day, indexed by the day each value became available."""
    data = cut(store.read(ONCHAIN))
    data = data.set_index(pd.to_datetime(data[AVAILABLE_AT], utc=True).dt.floor("D")).sort_index()
    data = data[~data.index.duplicated(keep="last")]
    data = data.reindex(pd.date_range(data.index.min(), data.index.max(), freq="D", tz="UTC"))
    return pd.DataFrame(
        {
            "mvrv": data["mvrv"],
            "mvrv_pct": data["mvrv"],
            "netflow": data["exchange_inflow"] - data["exchange_outflow"],
            "supply": data["exchange_supply"].pct_change(CHANGE_DAYS),
            "active": data["active_addresses"].pct_change(CHANGE_DAYS),
            "hash": data["hash_rate"].pct_change(CHANGE_DAYS),
            "fees": data["fees_btc"],
        }
    )


def flag(raw: pd.DataFrame, v: Variant) -> pd.Series:
    """True on the days the filter takes the rule flat: the lagged feature beyond its cut."""
    series = raw[v.feature]
    if v.feature == "mvrv_pct":
        rank = series.rolling(PCT_WINDOW, min_periods=PCT_MIN).rank(pct=True).shift(1)
        return rank >= PCT_CUT
    if v.horizon == "weekly":
        series = series.rolling(7).mean()
    z = rolling_z(series, Z_WINDOW, Z_MIN).shift(1)
    return (z > Z_CUT) if v.side > 0 else (z < -Z_CUT)


def evaluate(store: Store) -> tuple[list[Row], float, float]:
    """Every variant's row, the mean correlation and the effective trial count."""
    raw = raw_daily(store)
    bars = coin_bars(store, "BTC", "1d")
    outs, bases = [], {}
    for v in variants():
        out, base = run_variant(v, raw, bars, START, flag)
        outs.append(out)
        bases[v.name] = base
    rho = mean_correlation([o.daily for o in outs])
    n_eff = effective_count(len(outs), rho)
    floor = 1.0 / float(np.mean([len(o.daily) for o in outs]))
    variance = max(float(np.var([sharpe(o.daily) for o in outs], ddof=1)), floor)
    return [row_of(o, bases[o.variant.name], n_eff, variance) for o in outs], rho, n_eff


def onchain_filters_report(store: Store, _args: argparse.Namespace) -> str:
    """The pre-registered study."""
    rows, rho, n_eff = evaluate(store)
    winners = [r.name for r in rows if r.joins]
    verdict = (
        f"**{len(winners)} of {len(rows)} filters join:** {', '.join(winners)}."
        if winners
        else f"**None of the {len(rows)} filters joins.** No on-chain flag improved the trend rule by the "
        "pre-registered margin."
    )
    table = [
        [
            r.name, r.sharpe, r.base_sharpe, r.drawdown, r.base_drawdown, r.p_better, r.dsr,
            r.flagged_share, r.removed_mean, r.cheap_sharpe, "yes" if r.joins else "no",
        ]
        for r in rows
    ]  # fmt: skip
    headers = [
        "filter", "Sharpe", "base Sharpe", "max drawdown", "base drawdown", "P(Sharpe higher)",
        "Deflated Sharpe", "share of days flagged", "base return removed (annualised)", "Sharpe at 20 bps",
        "joins",
    ]  # fmt: skip
    return "\n\n".join(
        [
            f"# On-chain filters on the trend rule: 13 variants (trials {FIRST_TRIAL} to {FIRST_TRIAL + 12})",
            "Generated by `lab research onchain-filters`. Pre-registered in "
            "`docs/research/preregistration-onchain-filters.md` before any filter was run. BTC daily bars, "
            "2018-03-01 to 2024-12-31, 10 bps a side, features available two days late and lagged one more, "
            "2025+ unread.",
            verdict,
            f"Mean pairwise correlation of the 13 daily return series: {rho:.3f}; effective trial count "
            f"{n_eff:.1f} (plain count 13).",
            markdown_table(headers, table),
            f"Bar: Sharpe at least the base's plus {MIN_GAIN:.2f}, drawdown no larger, P(Sharpe higher) at "
            f"least {MIN_P_BETTER:.2f}, Deflated Sharpe at least {MIN_DSR:.2f}, flagged on at most 40% of "
            "days. 'Base return removed' is the annualised mean return of the unfiltered rule on the days "
            "the flag took it flat: a positive number means the filter removed good days.",
        ]
    )
