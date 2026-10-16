# Pre-registration: four new signal agents and an ensemble

Written and committed **before** any of these agents was run. Date: 2026-10-16. The owner asked for new ideas that can be combined into an ensemble at the end. These are research signal "agents" (a rule with its own position each day), not agents trained by the builder loop: the trading agents trained that way earlier overfit, so the honest route is a few pre-registered rules judged on data they were not tuned on.

## Window and costs

Coinbase BTC-USD and ETH-USD daily bars, **2018-01-01 to 2024-12-31** (`split.training`), the same dates for the candidate, every agent and the ensemble. The window starts in 2018 because the stablecoin-supply series starts in late 2017. **The 2025+ data is not read.** Each agent trades BTC and ETH with half the capital each, long or flat, decisions at the close, fills at the next open, 5 bps fee plus 5 bps slippage per side, positions capped at 1 and sized with the same 40% volatility target as the candidate.

## Agents (four trials, none tuned)

1. `rotation`: relative strength between the two coins. All the capital goes to the coin with the higher 90-day return, in that coin's own averaged-window trend rule (the candidate's rule); the other coin gets nothing. Switching costs the per-side cost on the capital moved.
2. `macro-riskon`: long both coins (volatility targeted) while the Nasdaq Composite (FRED `NASDAQCOM`, first-release values, known only from their `available_at`) is above its own 100-day average, flat otherwise. No crypto trend signal.
3. `liquidity`: long both coins (volatility targeted) while total stablecoin supply (DefiLlama) is higher than 30 days earlier, flat otherwise.
4. `dip-buy`: a short-term mean-reversion agent. Per coin, enter long when the close is above its 200-day average and the 2-day RSI is below 10; exit when the 2-day RSI is above 70 or the close falls below the 200-day average; volatility targeted.

Trials counted for the Deflated Sharpe: **31** (the 26 already counted, these 4, and the ensemble).

## Which agents join the ensemble (fixed in advance)

An agent joins only if its own Deflated Sharpe at 31 trials is at least **0.75** and the correlation of its daily returns with the candidate's is at most **0.85** (so it adds something different). Agents that fail are reported and left out.

## The ensemble and its decision rule

`ensemble` = the equal-weight average of the daily returns of the shadow candidate and every agent that joined (each as its own sleeve with equal capital). It is compared with the candidate on the same dates exactly as in the moments study: it **replaces** the candidate in paper trading only if the 20-day block-bootstrap probability that its Sharpe beats the candidate's is at least **0.80**, its maximum drawdown is no larger, and its Deflated Sharpe at 31 trials is at least **0.75**; it is a **risk reducer** if its volatility is at most 0.90 of the candidate's, its maximum drawdown is no larger, the probability is at least 0.40 and the Deflated Sharpe is at least 0.75 (with the usual scaled-down-candidate diagnostic). A passing ensemble would become a third shadow paper account only with the owner's go-ahead, and has no clean holdout (2025+ was read for its closest relatives), so forward paper trading is its only further evidence. If no agent joins, the report says so and the ensemble is not built.

## What this cannot show

Seven years of daily data and two coins, signals chosen by reasoning from the survey rather than discovered, and a stablecoin series that starts late in 2017. A signal that adds nothing alone can still help in an ensemble, but the rule above does not let it in.
