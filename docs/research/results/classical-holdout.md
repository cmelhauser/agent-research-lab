# One-shot holdout: sma100+voltarget

Run once on 649 daily bars from 2025-01-01, with 10 bps per side in costs. The rule and the three conditions were fixed before the holdout was read (`docs/research/preregistration-classical-holdout.md`).

**Confirmed**: holdout Sharpe is positive: yes; holdout drawdown is no worse than buy and hold's: yes; pooled alpha t against buy and hold is at least 2: yes.

| measure | sma100+voltarget | buy and hold |
|---|---|---|
| Sharpe (annualised) | 0.3918 | 0.076 |
| max drawdown | 0.2532 | 0.5308 |
| CAGR | 0.06596 | -0.05968 |

Alpha t against buy and hold: holdout only 0.56, pooled over the whole history 2.72. A holdout of this length can only detect a large difference, so a failed alpha test here is weak evidence either way.
