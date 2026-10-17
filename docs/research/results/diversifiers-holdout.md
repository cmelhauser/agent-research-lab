# One-shot holdout: the diversifier sleeves

Run once on 654 calendar days from 2025-01-01, with 10 bps per side in costs. The sleeves and the conditions were fixed before the holdout was read (`docs/research/preregistration-diversifiers-holdout.md`). Conditions per sleeve: a positive holdout Sharpe and a weekly correlation with the crypto bucket of at most 0.35. The choice of sleeves was informed by a research agent's look at 2025-26 prices, so this test is partly contaminated.

**Confirmed: `defensive-trend`, `faber-4`, `managed-futures`. The ensemble check passes**, so the confirmed sleeves are recommended to the owner as simulated paper accounts (none is added automatically).

| measure | defensive-trend | faber-4 | managed-futures |
|---|---|---|---|
| Sharpe (annualised) | 1.289 | 1.807 | 1.521 |
| max drawdown | 0.1247 | 0.06442 | 0.07695 |
| CAGR | 0.1562 | 0.1628 | 0.177 |
| weekly correlation with the crypto bucket | -0.04727 | 0.005406 | 0.0849 |
| weekly correlation with 50/50 BTC and ETH buy and hold | 0.03863 | 0.209 | 0.2049 |
| confirmed | True | True | True |

## Context: the same dates

| strategy | Sharpe | max drawdown | CAGR |
|---|---|---|---|
| crypto bucket | 0.835 | 0.2568 | 0.1869 |
| ensemble (bucket and confirmed sleeves) | 1.756 | 0.06628 | 0.1785 |

Ensemble check: holdout maximum drawdown no larger than the bucket's and Sharpe not more than 0.25 below it.
