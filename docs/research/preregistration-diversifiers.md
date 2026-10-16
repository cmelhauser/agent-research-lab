# Pre-registration: diversifier sleeves and a well-rounded ensemble

Written and committed **before** any sleeve was run. Date: 2026-10-16. The owner asked for strategies that diversify, boost and hedge the crypto paper accounts. Research notes: `docs/research/diversifiers-notes.md`. The 2025+ data is **not read**; the research subagent saw 2025-26 prices, so the sleeve choice is not blind, and any later look at 2025+ is at most a partly contaminated confirmation.

## Window and data

2019-06-01 to 2024-12-31 (`split.training`; DBMF's first bar is 2019-05-08). Crypto: the candidate `btc+eth-ensemble` and `dollar-weak`, from `lab research ensemble-two`'s legs. ETF sleeves: Yahoo daily adjusted closes (total return) from `lab data yahoo-daily` for BIL, GLD, IEF, SPY, PDBC and DBMF. ETFs trade on weekdays: a sleeve earns nothing on days its market is closed and holds its position through them.

## Sleeves (three trials, rules from the literature, not tuned)

1. `defensive-trend`: GLD and IEF, 50/50 of the sleeve; each is held while its adjusted close is above its own 200-trading-day average, otherwise that half is in BIL.
2. `faber-4`: SPY, IEF, GLD and PDBC, 25% each of the sleeve, same 200-day rule, BIL as the fallback.
3. `managed-futures`: DBMF held at all times.

A signal observed at a close is acted on one trading day later (a conservative fill), costing 10 bps per side on the position change. Unlevered.

## Crypto bucket and entry rule

The **crypto bucket** is the equal-weight average of the candidate's and `dollar-weak`'s daily returns (the paper accounts, with the third pending approval). A sleeve **joins** only if its own Sharpe is positive and the correlation of its weekly returns with the crypto bucket's is at most **0.35**.

## The ensemble and its decision (fixed in advance)

`ensemble` = equal capital in the crypto bucket and in each sleeve that joined, rebalanced daily. Judged against the crypto bucket on the same dates by the usual rules, with a 20-day block bootstrap (2,000 resamples) and the Deflated Sharpe at **40 trials** (36 already counted, 3 sleeves, the ensemble): it **replaces** it only if the probability that its Sharpe beats the bucket's is at least 0.80, its maximum drawdown is no larger, and its Deflated Sharpe is at least 0.75; it is a **risk reducer** if volatility is at most 0.90 of the bucket's, maximum drawdown no larger, the probability at least 0.40 and the Deflated Sharpe at least 0.75. These ETFs are not crypto strategies, so the question is whether they make the combination steadier, not whether they beat it. Any ETF sleeve becoming a paper account needs the owner's go-ahead and, for new tickers, a pre-registered one-shot holdout first. STRC stays a separate sleeve outside the ensemble.

## Also reported (descriptive, not decisions)

Each sleeve's correlation with the bucket in 2022; the bucket combined with the average of the joined sleeves at 100/0, 75/25 and 50/50.

## What this cannot show

Five and a half years, one rate cycle, a hedge that failed in some crashes and held in others, and sleeve choices informed by the subagent's look at 2025-26. Correlations are unstable; a low in-sample correlation is not a guarantee in the next crash.
