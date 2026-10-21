# Pre-registration: does the combination machinery transfer to 17 years of multi-asset trend? (trials 93 and 94)

Written and committed **before** any result was computed. Date: 2026-10-20. The gate and thread-parity findings rest on crypto's 5 to 7 usable years, where two validation years cannot separate a real effect from noise. Trend following on ETFs has far more history and several regimes (2008, 2011, 2015, 2018, 2020, 2022), so the *machinery* (cluster the agents, trust the clusters that have been working, or balance the threads by risk) can be tested where there is power. If it works there, the crypto result gains support from a different universe; if it fails, the crypto result was probably a feature of a short sample.

## Data

Yahoo daily adjusted closes (total return, `lab data yahoo-daily`, now fetched from 2003) for eleven ETFs: SPY, QQQ, IWM (US equities), EFA, EEM (developed and emerging equities), TLT, IEF, LQD (rates and credit), GLD, DBC (gold, commodities) and VNQ (real estate). The common history starts 2006-02-06 (DBC). **Nothing from 2025-01-01 is read**; that period stays untouched as a holdout for this universe. Trading days only, annualised with 252.

## The pool

Thirty-three agents: each of three long-or-flat rules on each ETF.
- `sma100`: long while the close is above its 100-day mean;
- `sma200`: the same with 200 days;
- `mom252`: long while the 252-day return is positive.

Each is sized by volatility: position = signal x min(1, 10% / the annualised standard deviation of the previous 20 daily returns), decided at the close and earned the next day, 5 bps per unit of position change. No parameter is tuned; they are the textbook choices, and all 33 agents are in the pool whether or not they did well.

## The candidates (trials 93 and 94) and the base

- **Base:** the equal mix of all 33 agents (`all-agents`).
- **`gate-trailing-etf` (trial 93):** the crypto `gate-trailing`, unchanged (4 clusters by correlation distance, refit every 60 trading days on earlier data, 60-day trailing Sharpe, 0.5 blend, 5 bps per unit of weight change). The state features come from SPY.
- **`thread-parity-etf` (trial 94):** the crypto `thread-parity`, unchanged (the same clusters, weights proportional to the inverse of each cluster's 60-day volatility).

Evaluation window: **2008-01-01 to 2024-12-31**; the earlier 23 months are the first training window.

## Decision rules (fixed now)

Each candidate is compared with the base by the lab's block bootstrap of the Sharpe difference and its drawdown.
- `gate-trailing-etf` **transfers** if its volatility is at most 0.9 times the base's, its maximum drawdown is no larger, its Sharpe is at least the base's, and the probability that its Sharpe beats the base's is at least 0.40 (the conditions of the crypto holdout).
- `thread-parity-etf` **transfers as a risk reducer** if its volatility is at most 0.9 times the base's, its maximum drawdown is no larger, and the probability that its Sharpe beats the base's is at least 0.40 (its Sharpe may be lower).

The report also shows both candidates and the base in three sub-periods (2008-2012, 2013-2018, 2019-2024) and the Deflated Sharpe at 94 trials, for information. Nothing is tuned after seeing the result.

## What this cannot show

ETF trend is a different return source from crypto trend, with lower volatility and a different mix of regimes, so a transfer shows the machinery is not an artefact of a short sample, not that the crypto edge is real. A failure here would not prove the crypto result wrong either. The 33 agents are all trend rules, which the crypto pool was not, so the cluster structure will differ.
