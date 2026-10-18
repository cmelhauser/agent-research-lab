# Pre-registration: one-shot holdout of the four third-batch joiners

Written and committed before any code that reads the 2025+ data for these agents was written. Date: 2026-10-17. The study this follows is `docs/research/results/ensemble-three-study.md` (pre-2025 data, pre-registered in `docs/research/preregistration-ensemble-three.md`). The 2025+ data has not been read for any of the ten agents; only the datasets' freshness will be refreshed (a data update, not a read of results) before the run.

## What is tested

The four agents that earned a place in the third batch, exactly as defined there and unchanged: `m2-accelerating`, `curve-steepening`, `nasdaq-trend` and `usdc-share`. They are run over all available history from 2019-06-01 (so they have their warm-up) and judged from **2025-01-01 to the latest closed day** (the data in the store at run time). The other six agents did not join and are not tested. The candidate's own 2025+ result and `dollar-weak`'s are already spent and known.

## Benchmark

A 50/50 BTC and ETH buy-and-hold portfolio rebalanced daily, without costs (the benchmark used for the earlier holdouts).

## Confirmed, per agent, only if all three hold (as for `dollar-weak` and `nfci-easing`)

1. Its holdout Sharpe is positive.
2. Its holdout maximum drawdown is no worse than the benchmark's.
3. Its alpha t-statistic against the benchmark, pooled over the whole history (2019-06 to the end of the holdout), is at least 2.0.

## The ensemble check (a decision on the set)

The equal-weight ensemble of the shadow candidate and every **confirmed** agent passes only if at least **two** agents are confirmed, its holdout Sharpe is **no lower than the candidate's** and its holdout maximum drawdown is **no larger than the candidate's**. If it passes, replacing the candidate in the shadow paper account with this ensemble is *recommended to the owner* (the owner decides; nothing is changed automatically). If it fails, nothing is recommended and the result is reported. Reported but not part of the decision: each agent's holdout drawdown, CAGR and holdout-only alpha t, the ensemble of the candidate and all four, and the `dollar-weak` figures for comparison.

## One shot

The command `lab research ensemble-three-holdout --confirm-one-shot` runs once and refuses a second run. The agents are not changed afterwards to improve the result, and the 2025+ data is spent for them.

## What a result can and cannot say

Under two years; macro filters change state rarely, so the number of independent observations is small. Four of the ten agents were picked on the same pre-2025 data, so some selection remains even after counting 51 trials, and `nasdaq-trend`'s correlation with the candidate (0.82) is close to the entry limit, so it adds little diversification. "Confirmed" means an agent did not break out of sample; "not confirmed" on conditions 1 or 2 is meaningful, on condition 3 alone it is weak evidence.
