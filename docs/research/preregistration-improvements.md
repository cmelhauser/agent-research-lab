# Pre-registration: costs, cash yield, a breakout signal and inverse-volatility weights

Written and committed **before** any of this was run. Date: 2026-10-16. Follows `docs/research/daily-bots-survey.md` (ideas 1 to 4). Data: Coinbase BTC-USD and ETH-USD daily bars, 2016-05-18 to 2024-12-31 (`split.training`), the same dates as `preregistration-portfolio.md`. **The 2025+ data is not read.** It has already been read for the two candidates below, so no variant here can claim a clean holdout.

Strategies in play: the **incumbent** (`sma100+voltarget` on BTC) and the **shadow candidate** (`btc+eth-ensemble`: half the capital in each of BTC and ETH, trend signal averaged over SMA 50/100/150/200, 40% volatility target). Same engine and conventions as before: decisions at the close, fills at the next open, long or flat only, no leverage.

## A. Higher costs (no new trials)

Re-run the incumbent and the shadow candidate at 10, 25 and 50 bps per side (fee plus slippage). Report Sharpe, maximum drawdown and CAGR beside BTC buy and hold. No decision rule: this shows whether the ranking survives realistic retail fees. Coinbase's current fee tiers could not be verified, so the range is deliberately wide.

## B. Interest on flat days (no new trials)

On each day, the share of capital not invested earns the effective federal funds rate (`fred/EFFR`, first-release values, known only from their `available_at`; annual percent divided by 365). Report Sharpe, drawdown and CAGR of the incumbent and the shadow candidate with and without it. This is an upper bound on what is practical: a Coinbase USD balance does not earn the fed funds rate, so the result says how much is on the table, not what the account would receive.

## C and D. Two new variants (two trials)

Compared with the shadow candidate `btc+eth-ensemble`, on the same dates:

| name | construction |
|---|---|
| `breakout-ensemble` | per asset, the position signal is the mean of eight 0/1 indicators: the four SMA indicators (50, 100, 150, 200) and four Donchian states with N = 20, 50, 100, 200 (enter long when the close is above the highest close of the previous N days, leave when it is below the lowest close of the previous N//2 days; flat until N bars of history exist), times the 40% volatility target; half the capital on each asset |
| `inverse-vol` | the shadow candidate's two legs, but weights proportional to 1 / (60-day realised volatility of each asset's daily log returns), normalised to sum to one, using data through the previous day only |

Trials counted for the Deflated Sharpe: 15 (the 10 classical rules, the 3 portfolio candidates, these 2), with the usual trial-variance floor.

**A variant becomes a second shadow paper account only if all hold:** (1) a 20-day block bootstrap (2,000 resamples, same series resampled together) gives probability at least 0.80 that its Sharpe beats the shadow candidate's; (2) its maximum drawdown is no larger than the shadow candidate's; (3) its Deflated Sharpe at 15 trials is at least 0.75. Otherwise nothing changes, and the result is reported as negative. A qualifying variant has no holdout to pass: its only further evidence is forward paper trading.

## What this cannot show

Two correlated assets and nine years of data. The survey flags that higher-than-assumed fees and the end of the early-sample bull markets are the main risks; part A is there to measure the first.
