# Pre-registration: perpetual-market data as filters on the trend rule (trials 127 to 144)

Written and committed 2026-10-27 **before** any filter was run. The audit (`docs/research/rejected-revisit.md`) found that the derivatives studies tested funding, open interest, positioning, taker flow and basis only as standalone 4-hour predictors on BTC, and had power to detect only a correlation of 0.04 to 0.12 on 1.7 to 3 years of data. They never tried these series the way `dollar-weak` and `nfci-easing` work: as a switch on the trend rule. This study does that, on daily bars, for BTC and (where the data exists) ETH.

## Data and window

Binance spot daily bars (resampled from hourly) for the coin; Binance USD-M perpetual funding (`binance/um/funding/<SYMBOL>`, BTC and ETH from 2020-01), perpetual hourly closes (basis), and for BTC only the metrics file (open interest, account long/short ratio, taker buy/sell ratio, from 2020-09). Evaluation window **2020-10-01 to 2024-12-31** (the common start); positions are computed on the full history so the 200-day rule has its warm-up. **The 2025+ data is not read.** Costs: 5 bps fee plus 5 bps slippage a side (the engine's base).

## Base and variants

The base is the unfiltered averaged-trend-times-volatility-target rule (`ensemble_rule`) on the coin's daily bars. Each variant multiplies it by "not flagged". A flag is true when the feature's 90-day trailing z-score (at least 60 days of history) is beyond 2 in the stated direction. **Every derivative feature is lagged one more day** (value through the previous UTC day), so nothing from the decision day is used. Features are subtractive filters only (they can take exposure off, never add).

| # | Flag (flat when) | Daily feature | Weekly feature | Coins |
|---|---|---|---|---|
| 1 | funding hot | day's summed funding rate, z > 2 | 7-day mean of it, z > 2 | BTC, ETH |
| 2 | funding cold | z < -2 | z < -2 | BTC, ETH |
| 3 | basis hot | perp close / spot close - 1, z > 2 | 7-day mean, z > 2 | BTC, ETH |
| 4 | open-interest surge | 1-day change in open interest, z > 2 | 7-day change, z > 2 | BTC |
| 5 | longs crowded | account long/short ratio, z > 2 | 7-day mean, z > 2 | BTC |
| 6 | taker selling | taker buy/sell ratio, z < -2 | 7-day mean, z < -2 | BTC |

Count: (1) 4 + (2) 4 + (3) 4 + (4) 2 + (5) 2 + (6) 2 = **18 trials**, numbered 127 to 144.

## Decision (fixed now)

A variant **joins** only if, over the evaluation window, all hold against its own base:

1. Sharpe at least the base's **plus 0.10**;
2. maximum drawdown no larger than the base's;
3. a 20-day circular block bootstrap (`lab.research.stress.bootstrap`) gives **P(Sharpe higher) of at least 0.80**;
4. the Deflated Sharpe at least **0.75**, with the effective trial count `rho + (1 - rho) * 18` from the variants' measured mean pairwise correlation of daily returns and the trial variance floored at 1/T;
5. the flag is on for **at most 40%** of the days.

No other metric can promote a variant. Also reported, descriptive: the share of days flagged, the Sharpe of the days a flag removed (a filter that removes good days is not helping), and the same table at 20 bps a side.

## What this cannot show

Four years is one market cycle and a funding or open-interest extreme is a rare event: a z beyond 2 flags about 2.5% of days if normal, more in practice, so a filter that matters in two or three episodes cannot be told from luck. A pass would justify a forward paper account, not a trade. A fail does not rule out an effect that is smaller than this sample can detect.
