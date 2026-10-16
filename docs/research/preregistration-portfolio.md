# Pre-registration: can breadth and averaging improve sma100+voltarget?

Written and committed **before** any candidate was run. Date: 2026-10-16.

## Question

The incumbent, `sma100+voltarget` on BTC, passed its one-shot 2025 holdout, but it is one asset and one window length. The two ideas with the best chance of an honest improvement, and no new tuned parameters, are:

1. **Averaging over window lengths** removes the choice of "100": the trend signal is the mean of four indicators (SMA 50, 100, 150, 200), times the same volatility targeting.
2. **Breadth**: running the same rule on ETH as well and splitting capital equally. Two imperfectly correlated return streams should lower volatility and drawdown for the same average return.

## Candidates (fixed here, all counted as trials)

| name | construction |
|---|---|
| `btc-ensemble` | BTC; position = mean(SMA 50, 100, 150, 200 trend indicators) x vol target 40% |
| `btc+eth` | half the capital in `sma100+voltarget` on BTC, half on ETH; daily returns averaged |
| `btc+eth-ensemble` | half in `btc-ensemble`, half in the same rule on ETH |

Incumbent for comparison: `sma100+voltarget` on BTC. Both ETH and BTC are Coinbase spot daily bars, long or flat only, decisions at the close and fills at the next open, 10 bps per side (5 fee plus 5 slippage). No leverage: each leg's exposure is at most 1, so the portfolio's is too. Rebalancing between legs is assumed free (a small error: noted in the report).

## Data and the holdout

Development data: 2016-05-18 (first ETH bar on Coinbase) to 2024-12-31, the same cut as everything else (`split.training`). Every candidate is compared with the incumbent over **exactly the same dates**. **The 2025+ data is not read by this study.** The incumbent's holdout was spent, but none of these candidates has seen it, so it remains a one-shot holdout for whichever candidate is chosen.

## Trials

13 = the 10 classical rules already counted + these 3. The Deflated Sharpe uses 13 trials and the same trial-variance floor as `classical.py`.

## Decision rule (fixed in advance)

A candidate **replaces the incumbent in paper trading** only if all hold on the development window:

1. block-bootstrap probability that its Sharpe beats the incumbent's is at least **0.80** (20-day blocks, 2,000 resamples, same series resampled together);
2. its maximum drawdown is **no larger** than the incumbent's;
3. its Deflated Sharpe at 13 trials is at least **0.75**.

If several qualify, take the one with the highest bootstrap probability. If none qualifies, the incumbent stays and the result is recorded as negative. Whichever wins would then still face its own one-shot 2025+ holdout (`lab research` command to be added at that point) before any real-money discussion, and paper trading in parallel as a shadow account.

## What this cannot show

Two assets in one asset class are highly correlated in crashes, so breadth helps less than it would across asset classes. Nine years of daily data is a modest sample. The report states the uncertainty (bootstrap interval) next to every comparison.
