# Pre-registration: state-space, regime-switching, long-memory and lead-lag models

Written and committed **before** any of these variants was run. Date: 2026-10-16. A second pass at the time-series question after `docs/research/preregistration-moments.md`, which tested EWMA, HAR and GARCH volatility, a skewness and kurtosis overlay, a PCA absorption ratio and an AR(5) signal (none replaced the candidate; AR(5) had no out-of-sample skill; the ARIMA report had negative skill). This pass uses the other standard time-series tools.

## Setup

Base strategy and comparisons are the same as for the moments study: the shadow candidate `btc+eth-ensemble` (half the capital in each of BTC and ETH; per asset the mean of the SMA 50/100/150/200 indicators times the 40% volatility target; long or flat; fills at the next open; 5 bps fee plus 5 bps slippage per side). Each variant changes one thing. Data: Coinbase BTC-USD and ETH-USD daily bars, 2016-05-18 to 2024-12-31 (`split.training`), the same dates for the candidate and every variant. **The 2025+ data is not read.**

Wherever a variant needs history to fit a model (500 observations for models 1 and 2, 250 for 3 and 4), it uses the candidate's own position until it has it, so every variant trades from the first day.

## Variants (four trials)

1. `kalman-trend`: a local linear trend state-space model (`statsmodels` `UnobservedComponents`, level plus slope) on the log close; parameters refit by maximum likelihood on past data every 90 days (at least 500 observations); the **filtered** slope at each close (a forward recursion that uses only data up to that close, with the parameters from the last refit) replaces the SMA indicators: indicator 1 if the filtered slope is positive, otherwise 0; volatility targeting unchanged.
2. `markov-vol`: a two-regime Markov-switching model of daily log returns in percent (constant mean, switching variance; `MarkovRegression`), refit every 90 days on past data (at least 500 observations), with the **filtered** probability of the high-variance regime at each close (forward recursion, parameters from the last refit); the candidate's position is halved on days when that probability exceeds 0.5.
3. `hurst-filter`: a variance-ratio estimate of the Hurst exponent over the trailing 250 days (slope of log variance of k-day log price changes against log k, k in 1, 2, 4, 8, 16, divided by two); the candidate's position is halved on days when it is not above 0.5 (no persistence in the trend).
4. `leadlag`: a VAR(1) on the daily log returns of BTC and ETH fitted by OLS on an expanding window (refit every 30 days, at least 250 observations); each asset's next-day return is forecast from both assets' latest returns; indicator 1 if the forecast is positive, otherwise 0; volatility targeting unchanged.

Trials counted for the Deflated Sharpe: **26** (the 22 already counted plus these 4), with the usual trial-variance floor.

## Decision rules (fixed in advance)

Exactly as in the moments study, with a 20-day block bootstrap (2,000 resamples) against the candidate:

* **Replacement:** probability its Sharpe beats the candidate's at least **0.80**, maximum drawdown no larger, Deflated Sharpe at 26 trials at least **0.75**.
* **Risk reducer:** annualised volatility at most **0.90** of the candidate's, maximum drawdown no larger, probability its Sharpe beats the candidate's at least **0.40**, Deflated Sharpe at least 0.75.

The report also shows, for any risk reducer, the candidate scaled down to the same average exposure, because holding less is not a better model. Anything meeting a rule is reported to the owner; none becomes a paper account without the owner's go-ahead, and none has a holdout to pass (2025+ was read for its closest relatives).

## Context tables (not decision inputs)

Autocorrelation of daily returns and of squared returns (Ljung-Box, 10 lags); an ARCH-effect test; the full-history Hurst estimate; and Granger-causality tests of BTC on ETH and ETH on BTC returns (1 lag). These describe whether direction or volatility is serially dependent and whether one coin leads the other.

## What this cannot show

The filters need long samples, daily bars are noisy, and two coins that move together make lead-lag weak by construction. A Markov-switching fit can fail to converge on some windows; a failed fit leaves the previous parameters in place.
