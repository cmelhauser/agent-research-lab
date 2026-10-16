# Pre-registration: one-shot holdout of dollar-weak and nfci-easing

Written and committed before any code that reads the 2025+ data for these agents was written. Date: 2026-10-16. The studies this follows are `docs/research/results/ensemble-two-study.md` (pre-2025 data, pre-registered in `docs/research/preregistration-ensemble-two.md`) and the first batch in `docs/research/results/ensemble-study.md`.

## What is tested

The two agents that earned a place in the second batch, exactly as defined there and unchanged:

* `dollar-weak`: long BTC and ETH (half the capital each, 40% volatility target, the same costs of 5 bps fee plus 5 bps slippage per side) while the broad dollar index (FRED `DTWEXBGS`, first releases, usable from `available_at`) is below its own 100-observation average.
* `nfci-easing`: the same, while the Chicago Fed financial conditions index (FRED `NFCI`) is below its own 52-observation average.

The agents are run over all available history from 2019-06-01 (so they have their warm-up) and judged from **2025-01-01 to the latest closed day** (the data in the store at run time: BTC and ETH daily bars; FRED values as first released and available by then). The 2025+ data has not been read for either agent. The shadow candidate's own 2025+ result is already known (`docs/research/results/portfolio-holdout.md`) and is not being tested here.

## Benchmark

A 50/50 BTC and ETH buy-and-hold portfolio rebalanced daily, without costs (the benchmark used for the candidate's holdout).

## Confirmed, per agent, only if all three hold

1. Its holdout Sharpe is positive.
2. Its holdout maximum drawdown is no worse than the benchmark's.
3. Its alpha t-statistic against the benchmark, pooled over the whole history (2019-06 to the end of the holdout), is at least 2.0.

## Decision for the next step

If **both** agents are confirmed, the equal-weight ensemble of the shadow candidate and the two agents becomes a third shadow paper-trading account (simulated, no real orders), which the owner has approved in advance for exactly this case. If only one is confirmed, or none, no account is added and the result is reported for the owner to decide. The ensemble's holdout figures (candidate plus the two agents, equal weight) and the candidate's are reported for comparison but are **not** part of the decision.

## One shot

The command `lab research ensemble-holdout --confirm-one-shot` runs once and refuses a second run. Whatever it shows, the agents are not changed afterwards to improve the result, and the 2025+ data is spent for them.

## What a result can and cannot say

The holdout is under two years, so only a large difference is detectable. "Confirmed" means an agent did not break out of sample and kept its risk reduction; it does not prove an edge, and for slow macro filters the number of independent observations in the window is small. "Not confirmed" on conditions 1 or 2 is meaningful; on condition 3 alone it is weak evidence.
