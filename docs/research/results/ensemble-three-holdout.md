# One-shot holdout: the four third-batch joiners

Run once on 654 daily bars from 2025-01-01, with 10 bps per side in costs. The agents, the benchmark and the conditions were fixed before the holdout was read (`docs/research/preregistration-ensemble-three-holdout.md`). Conditions per agent: positive holdout Sharpe, holdout drawdown no worse than the 50/50 BTC and ETH buy and hold, and a pooled alpha t against it of at least 2. Ensemble check: at least 2 agents confirmed, and the ensemble's holdout Sharpe no lower and drawdown no larger than the candidate's.

**Enough agents are confirmed, but the ensemble check fails**, so nothing is recommended.

| measure | m2-accelerating | curve-steepening | nasdaq-trend | usdc-share |
|---|---|---|---|---|
| Sharpe (annualised) | 0.6752 | 0.05725 | -0.6237 | -0.005729 |
| max drawdown | 0.3122 | 0.3955 | 0.6041 | 0.3111 |
| CAGR | 0.1871 | -0.03609 | -0.2392 | -0.03747 |
| alpha t, holdout only | 1.551 | -0.01121 | -1.487 | -0.1097 |
| alpha t, pooled over the whole history | 2.162 | 2.326 | 0.8836 | 2.752 |
| confirmed | True | True | False | False |

## Context (not part of the decision): the same dates

| strategy | Sharpe | max drawdown | CAGR |
|---|---|---|---|
| btc+eth-ensemble | 0.5495 | 0.2071 | 0.0991 |
| ensemble (candidate and confirmed agents) | 0.4476 | 0.291 | 0.08861 |
| ensemble (candidate and all four) | 0.114 | 0.3297 | -0.0041 |
| dollar-weak | 0.9227 | 0.3438 | 0.2659 |
| 50/50 buy and hold | 0.07244 | 0.6002 | -0.1022 |

A holdout of this length can only detect a large difference, and a macro filter changes state rarely, so the number of independent observations is small.
