# Pre-registration: variance models, higher moments, PCA and AR

Written and committed **before** any of these variants was run. Date: 2026-10-16. Prior findings it builds on: a causal GARCH(1,1) forecast ranks next-day absolute returns (rank correlation 0.23, `docs/research/results/volatility-regime.md`) while ARIMA return forecasts have negative skill (`docs/research/results/arima-skill.md`). So the working hypotheses are that **variance is forecastable and direction mostly is not**, and the experiments ask whether better variance forecasts, tail-shape signals and a cross-asset factor reduce volatility without costing Sharpe.

## Setup

Base strategy: the shadow candidate `btc+eth-ensemble` (half the capital in each of BTC and ETH; per asset the mean of the SMA 50/100/150/200 indicators times a volatility-targeting factor `min(1, 0.40 / annualised volatility estimate)`; long or flat; fills at the next open; 5 bps fee plus 5 bps slippage per side). Each variant changes **one** thing. Data: Coinbase BTC-USD, ETH-USD and LTC-USD daily bars (LTC only feeds variant 5), common window **2016-08-17 to 2024-12-31** (`split.training`). **The 2025+ data is not read.** Candidate and variants are compared on exactly the same dates.

## Variants (six trials)

1. `ewma-vol`: the volatility estimate is a RiskMetrics EWMA of squared daily log returns, lambda 0.94 (at least 30 observations).
2. `har-vol`: the estimate is a HAR forecast of next-day variance. The daily variance proxy is Parkinson's range estimator, ln(H/L)^2 / (4 ln 2). Regress next-day variance on [1, today's, the 5-day mean, the 22-day mean] by OLS on an expanding window, refit every 30 days, at least 250 observations, forecast floored at a quarter of the trailing 30-day mean. Annualised by times 365.
3. `garch-vol`: the estimate is the one-step GARCH(1,1) variance forecast from `lab.research.regime.garch_variance` (refit every 60 days, at least 500 observations; before that, the 30-day trailing estimate of the base strategy).
4. `moment-overlay`: exposure is halved on days when the 60-day excess kurtosis of daily log returns is above its own expanding 80th percentile **or** the 60-day skewness is below its own expanding 20th percentile (at least 250 observations of history; no flag before). Computed per asset.
5. `absorption-overlay`: PCA of the 60-day correlation matrix of daily log returns of BTC, ETH and LTC; the absorption ratio is the largest eigenvalue divided by three (the share of variance one common factor explains, after Kritzman et al., 2011). Exposure of both legs is halved on days when it is above its own expanding 80th percentile (at least 250 observations).
6. `ar-trend`: the trend indicators are replaced by one AR(5) forecast of next-day log return (OLS, expanding window, refit every 30 days, at least 250 observations); indicator is 1 if the forecast is positive and 0 otherwise; volatility targeting unchanged. Expected to fail, given the ARIMA result; it is included because it was asked for and is counted as a trial.

Trials counted for the Deflated Sharpe: **22** (the 16 already counted plus these 6), with the usual trial-variance floor.

## Decision rules (fixed in advance)

For each variant against the candidate, with a 20-day block bootstrap (2,000 resamples):

* **Replacement:** probability its Sharpe beats the candidate's at least **0.80**, maximum drawdown no larger, Deflated Sharpe at 22 trials at least **0.75**.
* **Risk reducer:** annualised volatility at most **0.90** of the candidate's, maximum drawdown no larger, probability its Sharpe beats the candidate's at least **0.40** (not clearly worse), Deflated Sharpe at least 0.75.

Anything meeting either rule is reported to the owner as a possible third shadow paper account; none is started without the owner's go-ahead. A qualifying variant has no holdout to pass (2025+ was read for its closest relatives), so forward paper trading is its only further evidence.

## Context tables (not decision inputs)

Variance-forecast quality for BTC and ETH: QLIKE loss of each forecaster against the next day's Parkinson variance, as a ratio to the base 30-day trailing estimate (below 1 is better), and its Spearman correlation with next-day Parkinson volatility. Return predictability: out-of-sample R-squared of the AR(5) forecast against a zero forecast (Campbell and Thompson, 2008) and its hit rate; Spearman correlation of 60-day skewness and kurtosis with the next 5-day return.

## What this cannot show

Daily data and a range-based variance proxy are crude next to intraday realised variance. Three highly correlated coins make the PCA nearly one-factor already. The overlays' thresholds (80th and 20th percentile, halving) are conventional choices, not tuned; a different choice would be another trial.
