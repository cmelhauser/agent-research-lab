# Pre-registration: funding-rate regimes as filters on the trend rule (trials 176 to 183)

Written and committed 2026-10-29 **before** any filter was run. Candidate 3 of `docs/research/new-return-sources.md`: the perpetual funding rate as a *persistent-state* filter on the existing book, not as a standalone signal (closed: `results/derivs-confirmation.md`) and not as an extreme-event flag (closed: `results/derivs-filters.md`, where funding hot and cold at a z beyond 2 did not join). The "longer history" is Binance funding from 2020-01 rather than 2020-10 (the derivatives-filter study started where open interest begins); it adds nine months, so the gain is modest and the real difference is the regime formulation. **The 2025+ data is not read.**

## Data and window

Binance spot daily bars (resampled from hourly) for BTC and ETH, and Binance USD-M perpetual funding (`binance/um/funding/<SYMBOL>`, three settlements a day, summed into a daily rate), cut on `available_at` before 2025-01-01. Evaluation window **2020-03-01 to 2024-12-31** (after the 30-day regime warm-up; the percentile rule needs 180 days and is flat until then, which counts against it). Positions are computed on the full pre-2025 history so the 200-day rule has its warm-up. Costs: 5 bps fee plus 5 bps slippage a side. Coinbase INTX funding (from 2023-03) is a second venue with too little history and is not used.

## Base and variants (fixed now)

The base is the unfiltered averaged-trend-times-volatility-target rule (`ensemble_rule`) on the coin's daily bars. Each variant multiplies it by "not flagged" (subtractive only). Let F7, F30 and F90 be the trailing 7-, 30- and 90-day means of the daily summed funding rate. **Every feature is lagged one more day** (through the previous UTC day), as in every filter study.

| # | flat when | regime hypothesis |
|---|---|---|
| 1 | negative regime: F30 < 0 | shorts paying for a month is a bearish positioning regime |
| 2 | froth regime: F30 above its trailing 365-day 90th percentile (at least 180 days of F30) | a month of unusually rich funding marks a crowded long |
| 3 | cooling: F30 < F90 | positioning momentum turning down |
| 4 | no confirmation: F7 <= 0 | the trend is held only while longs pay, a consensus check |

Each on BTC and ETH: **8 trials, 176 to 183** (BTC 176-179, ETH 180-183).

## Decision (fixed now)

The bar of the derivatives-filter study. A variant **joins** only if, over the evaluation window against its own base: Sharpe at least the base's **plus 0.10**; maximum drawdown no larger; a 20-day circular block bootstrap (`lab.research.stress.bootstrap`) gives **P(Sharpe higher) of at least 0.80**; Deflated Sharpe at least **0.75** with effective trials `rho + (1 - rho) * 8` from the variants' mean pairwise correlation and the trial variance floored at 1/T; flagged on **at most 40%** of days. Descriptive only: the share of days flagged, the annualised base return the flag removed, the Sharpe at 20 bps a side.

## After the study

A joiner gets a one-shot 2025+ holdout under holdout rule v2 (`lab.research.holdout_rule.claim` first, pre-registered separately, only after the owner agrees). Nothing changes in an account on development evidence. The derivatives study's only joiner was rejected on its holdout, so a joiner here is expected to be shaky.

## What this cannot show

Under five years and one and a bit cycles; funding was negative for only a few stretches (2020, mid-2021, 2022), so rules 1 and 4 are judged on a handful of episodes. Variants that share one trend rule and one coin are highly correlated, which the effective-trial count uses. The realistic outcome is "none join", which closes candidate 3.
