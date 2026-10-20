# Pre-registration: one-shot holdout of `sol-trend` and its ensemble

Written and committed before any code that reads the 2025+ data for XRP or SOL was written. Date: 2026-10-19. The study this follows is `docs/research/results/altcoins-study.md` (pre-2025 data, pre-registered in `docs/research/preregistration-altcoins.md`, trials 65 to 68). The owner approved writing this pre-registration; **running it needs the owner's separate go-ahead.** The 2025+ data has not been read for any altcoin agent; only the datasets' freshness will be refreshed (a data update, not a read of results) before the run.

## What is tested

The one agent that earned a place in the altcoin study, exactly as defined there and unchanged: `sol-trend` (the shadow candidate's rule, the mean of the 50/100/150/200-day SMA indicators times the 40% volatility target, long or flat, on Binance `SOLUSDT` daily bars). It runs over all available history from 2021-01-01 (its warm-up) and is judged from **2025-01-01 to the latest closed day** in the store at run time. `xrp-sol-trend`, `four-coin` and `breadth` did not qualify and are not tested; `xrp-trend` was already counted in the third batch and is not retested. The candidate's own 2025+ result is already spent and known.

## Benchmark

A 50/50 BTC and ETH buy-and-hold portfolio rebalanced daily, without costs (the benchmark used for every earlier holdout). SOL buy and hold is printed beside it for context and is not a decision input.

## Confirmed only if all three hold (as for `dollar-weak` and the third-batch joiners)

1. Its holdout Sharpe is positive.
2. Its holdout maximum drawdown is no worse than the benchmark's.
3. Its alpha t-statistic against the benchmark, pooled over the whole history (2021-01 to the end of the holdout), is at least 2.0.

## The ensemble check

The equal-weight ensemble of the shadow candidate and `sol-trend` passes only if `sol-trend` is confirmed, the ensemble's holdout Sharpe is **no lower than the candidate's** and its holdout maximum drawdown is **no larger than the candidate's**. Only one agent joined, so the earlier rule's "at least two confirmed" is replaced by "the one joiner confirmed"; this is written down before the run and is not relaxed afterwards. If the check passes, a SOL leg in the shadow paper account (a half-and-half mix of BTC and ETH with SOL as a third coin) is *recommended to the owner*, who decides; nothing changes automatically. If it fails, nothing is recommended and the result is reported. Reported but not part of the decision: both legs at 30 bps per side, holdout CAGR and holdout-only alpha t, and SOL buy and hold.

## One shot

The command `lab research altcoins-holdout --confirm-one-shot` (to be written only after this document is committed) runs once and refuses a second run, recording itself in `docs/research/holdout-records.jsonl`. The agent is not changed afterwards to improve the result, and the 2025+ data is spent for it.

## What a result can and cannot say

The development result rests on four years and on SOL's 2021, where its Sharpe was 3.4, while 2022 was a loss and 2024 was weaker than the candidate. The coin was named by the owner in 2026, knowing it survived, so some survivorship in the choice remains whatever the holdout shows: a failed holdout is informative, a pass does not remove it. The holdout is about 21 months of one regime. "Confirmed" means the agent did not break out of sample; it does not mean SOL will keep a trend premium.
