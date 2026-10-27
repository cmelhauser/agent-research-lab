# Pre-registration: on-chain data as filters on the trend rule (trials 145 to 157)

Written and committed 2026-10-27 **before** any filter was run. The earlier on-chain studies (`onchain`, `onchain-confirm`) tested CoinMetrics series only as standalone 4-hour predictors with about 3 years of data. The perpetual-market study (`preregistration-derivs-filters.md`) showed the better question is the one `dollar-weak` answers: does a series work as a switch on the trend rule? This study asks it of the on-chain series, on the longest history we have.

## Data and window

Binance spot daily BTC bars (from hourly) and CoinMetrics daily BTC on-chain metrics (`coinmetrics/onchain/btc`: MVRV, exchange inflow and outflow, exchange supply, active addresses, hash rate, fees). BTC only: no ETH on-chain series is stored. Evaluation window **2018-03-01 to 2024-12-31** (after the 200-day warm-up of the rule on the first Binance bars, 2017-08); positions are computed on the full pre-2025 history. **The 2025+ data is not read.** Costs: 5 bps fee plus 5 bps slippage a side.

## Availability

Each on-chain day is available two days after it starts (the store's lag, because the series are reconstructed and revised). The series is indexed by the day it became available, then lagged **one more day** like every other feature: the value of day D is first used on day D+3. The store keeps the first value we fetched, not the first published, so results are somewhat optimistic; a pass is read with that in mind.

## Base and variants

The base is the unfiltered averaged-trend-times-volatility-target rule (`ensemble_rule`). Each variant multiplies it by "not flagged"; filters can only take exposure off. A z-flag is true when the feature's 90-day trailing z-score (at least 60 days) is beyond 2 in the stated direction. The weekly version applies the same flag to the 7-day mean of the daily feature.

| # | Flat when | Feature | Horizons |
|---|---|---|---|
| 1 | MVRV hot | MVRV, z > 2 | daily, weekly |
| 2 | MVRV top decile | MVRV rank in its trailing 730 days (at least 365 days) at or above the 90th percentile | daily |
| 3 | exchange inflow surge | inflow minus outflow (BTC), z > 2 | daily, weekly |
| 4 | exchange supply rising | 30-day change of exchange supply, z > 2 | daily, weekly |
| 5 | activity collapse | 30-day change of active addresses, z < -2 | daily, weekly |
| 6 | hash-rate drop | 30-day change of hash rate, z < -2 | daily, weekly |
| 7 | fee spike | fees (BTC), z > 2 | daily, weekly |

Count: 2 + 1 + 2 + 2 + 2 + 2 + 2 = **13 trials**, numbered 145 to 157.

## Decision (fixed now)

The same bar as the derivatives study. A variant **joins** only if, over the evaluation window, all hold against the base: Sharpe at least the base's **plus 0.10**; maximum drawdown no larger; a 20-day circular block bootstrap (`lab.research.stress.bootstrap`) gives **P(Sharpe higher) of at least 0.80**; the Deflated Sharpe at least **0.75** with effective trials `rho + (1 - rho) * 13` from the variants' mean pairwise correlation and the trial variance floored at 1/T; flagged on **at most 40%** of days. Descriptive only: the share of days flagged, the annualised base return the flag removed, and the Sharpe at 20 bps a side.

## After the study

A variant that joins gets a one-shot 2025+ holdout under holdout rule v2 (`preregistration-holdout-rule-v2.md`), pre-registered separately before it is coded, and only after the owner agrees. Nothing is added to any account on development evidence alone. The derivatives study's only joiner was rejected on its holdout (`results/derivs-holdout.md`), so a joiner here is expected to be shaky: the realistic good outcome is a clean "none join".

## What this cannot show

Six and a half years is one and a half market cycles; an extreme on-chain reading is a rare event and a filter that matters in two or three episodes cannot be told from luck. Sharing one trend rule and one coin, the variants are highly correlated, which the effective-trial count uses.
