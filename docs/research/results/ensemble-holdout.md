# One-shot holdout: dollar-weak and nfci-easing

Run once on 653 daily bars from 2025-01-01, with 10 bps per side in costs. The agents, the benchmark and the three conditions were fixed before the holdout was read (`docs/research/preregistration-ensemble-holdout.md`). Conditions per agent: positive holdout Sharpe, holdout drawdown no worse than the 50/50 BTC and ETH buy and hold, and a pooled alpha t against it of at least 2.

**Not both agents are confirmed**, so no third account is added; the owner decides next.

| measure | dollar-weak | nfci-easing |
|---|---|---|
| Sharpe (annualised) | 1.06 | -0.3126 |
| max drawdown | 0.3438 | 0.455 |
| CAGR | 0.3218 | -0.1159 |
| alpha t, holdout only | 2.138 | -0.658 |
| alpha t, pooled over the whole history | 3.13 | 1.375 |
| confirmed | True | False |

## Context (not part of the decision): the same dates

| strategy | Sharpe | max drawdown | CAGR |
|---|---|---|---|
| btc+eth-ensemble | 0.5674 | 0.2071 | 0.1034 |
| ensemble (candidate and both agents) | 0.5291 | 0.2535 | 0.09939 |
| 50/50 buy and hold | 0.08056 | 0.6002 | -0.09837 |

A holdout of this length can only detect a large difference, and a macro filter changes state rarely, so the number of independent observations is small. The candidate's own holdout was spent earlier (`docs/research/results/portfolio-holdout.md`).
