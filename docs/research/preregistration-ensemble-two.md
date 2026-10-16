# Pre-registration: a second batch of signal agents

Written and committed **before** any of these agents was run. Date: 2026-10-16. Follows `docs/research/preregistration-ensemble.md`, whose first batch (rotation, macro risk-on, stablecoin liquidity, dip-buying) produced no agent that met the entry rule. This batch tries different market-wide filters and one volatility-compression rule. A trend rule on more coins was considered and dropped: the only listing-safe basket (BTC, ETH, LTC, BCH) was already worse than BTC+ETH (`docs/research/results/basket-study.md`) and any larger basket would be built from today's survivors.

## Window and costs

Coinbase BTC-USD and ETH-USD daily bars, **2019-06-01 to 2024-12-31** (`split.training`), the same dates for the candidate and every agent. The window starts in mid-2019 because the broad dollar index in the store starts in February 2019 and needs 100 observations. **The 2025+ data is not read.** Each agent trades BTC and ETH with half the capital each, long or flat, decisions at the close, fills at the next open, 5 bps fee plus 5 bps slippage per side, positions capped at 1 and sized with the candidate's 40% volatility target. FRED values are first releases and are usable only from their `available_at`.

## Agents (four trials, none tuned)

1. `vix-calm`: long both coins while the VIX (FRED `VIXCLS`) is below its own 100-observation average, flat otherwise.
2. `dollar-weak`: long both coins while the broad trade-weighted dollar index (FRED `DTWEXBGS`) is below its own 100-observation average, flat otherwise.
3. `nfci-easing`: long both coins while the Chicago Fed National Financial Conditions Index (FRED `NFCI`, weekly; lower means looser conditions) is below its own 52-observation average, flat otherwise.
4. `squeeze-breakout`: per coin, a volatility-compression breakout. A squeeze is a 20-day Bollinger bandwidth (2 standard deviations, relative to the 20-day mean) in the lowest 20% of its trailing 120 days. Enter long when the close is above the upper band on a day within the five days after a squeeze; exit when the close falls below the 20-day mean.

Trials counted for the Deflated Sharpe: **36** (the 31 already counted, these 4, and the ensemble).

## Entry rule, ensemble and decision (unchanged from the first batch)

An agent joins only if its Deflated Sharpe at 36 trials is at least **0.75** and the correlation of its daily returns with the candidate's is at most **0.85**. The ensemble is the equal-weight average of the candidate and every agent that joined, and is compared with the candidate exactly as before: it **replaces** it only if the 20-day block-bootstrap probability that its Sharpe beats the candidate's is at least **0.80**, its maximum drawdown is no larger and its Deflated Sharpe at 36 trials is at least **0.75**; it is a **risk reducer** if its volatility is at most 0.90 of the candidate's, its maximum drawdown is no larger, the probability is at least 0.40 and the Deflated Sharpe is at least 0.75, with the scaled-down-candidate diagnostic. Nothing passing becomes a paper account without the owner's go-ahead. STRC stays a separate safe sleeve outside the ensemble. If no agent joins, no ensemble is built, and a descriptive all-agents mix is reported but is not a decision input.

## What this cannot show

Five and a half years of daily data and two coins. Macro filters change slowly and so give few independent observations. Each new batch lowers the Deflated Sharpe of every earlier and later agent, which is the point of counting trials.
