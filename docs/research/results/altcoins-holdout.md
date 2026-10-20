# One-shot holdout: sol-trend

Run once on 638 daily bars from 2025-01-01 at 10 bps per side. Fixed before the holdout was read (`docs/research/preregistration-altcoins-holdout.md`): positive holdout Sharpe, holdout drawdown no worse than the 50/50 BTC and ETH buy and hold, pooled alpha t against it of at least 2; ensemble check: confirmed, and the ensemble's holdout Sharpe no lower and drawdown no larger than the candidate's.

**`sol-trend` is confirmed, but the ensemble check fails**, so nothing is recommended.

| measure | sol-trend |
|---|---|
| Sharpe (annualised) | 0.4028 |
| max drawdown | 0.2846 |
| CAGR | 0.0716 |
| alpha t, holdout only | 0.5059 |
| alpha t, pooled over the whole history | 2.638 |
| confirmed | True |

## Context (not part of the decision): the same dates

| strategy | Sharpe | max drawdown | CAGR |
|---|---|---|---|
| btc+eth-ensemble | 0.7288 | 0.2071 | 0.1402 |
| sol-trend | 0.4028 | 0.2846 | 0.0716 |
| ensemble (candidate and sol-trend) | 0.591 | 0.2275 | 0.1091 |
| sol-trend at 30 bps per side | 0.3124 | 0.2973 | 0.04798 |
| SOL buy and hold | 0.0368 | 0.7626 | -0.2365 |
| 50/50 BTC and ETH buy and hold | 0.1379 | 0.6002 | -0.07119 |

About 21 months of one regime; SOL was named by the owner in 2026 knowing it survived, so a pass does not remove survivorship from the choice.
