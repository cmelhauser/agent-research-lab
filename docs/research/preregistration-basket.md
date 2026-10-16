# Pre-registration: a four-coin basket

Written and committed **before** any basket result was computed. Date: 2026-10-16. Follows `docs/research/daily-bots-survey.md` (idea 5) and `docs/research/preregistration-improvements.md`.

## Why this basket and not a bigger one

The survey's main warning about multi-coin tests is survivorship: building a basket from today's list of coins keeps only the winners. The universe here is fixed by a rule that does not look at returns: **the four coins Coinbase supported for trading by the end of 2017 (BTC, ETH, LTC and BCH)**. Coinbase did not list others before 2018, all four were among the largest coins then, and all four still trade, so no coin was dropped. The rule would be unsafe for any later date (coins listed later and then delisted are not in today's product list), which is why the basket stops at four.

## Candidate and comparison

`four-coin-ensemble`: a quarter of the capital in each of BTC, ETH, LTC and BCH; on each asset the position is the shadow candidate's rule (the mean of the SMA 50/100/150/200 indicators times the 40% volatility target); long or flat; Coinbase daily bars; decisions at the close and fills at the next open; 5 bps fee plus 5 bps slippage per side; leg returns averaged, rebalancing between legs assumed free. It is compared with the shadow candidate `btc+eth-ensemble` on **exactly the same dates**: 2017-12-20 (BCH's first Coinbase bar) to 2024-12-31 (`split.training`). **The 2025+ data is not read.**

## Trials and decision rule

16 trials for the Deflated Sharpe (the 15 already counted plus this one), with the usual trial-variance floor. The basket becomes a third shadow paper account only if all hold, exactly as for the earlier variants: (1) a 20-day block bootstrap (2,000 resamples) gives probability at least **0.80** that its Sharpe beats the shadow candidate's; (2) its maximum drawdown is no larger than the shadow candidate's; (3) its Deflated Sharpe at 16 trials is at least **0.75**. Otherwise nothing changes. A qualifying basket has no holdout to pass (2025+ was already read for its closest relatives), so forward paper trading is its only further evidence. The report also lists each coin's own single-asset result for context; that table is not a decision input.

## What this cannot show

Coinbase's early coin list is a small, hand-picked-by-time-of-listing set, four highly correlated assets, and a seven-year window that starts at the top of the 2017 boom. A positive result would be weak; a negative one is informative.
