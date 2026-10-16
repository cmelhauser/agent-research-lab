# One-shot holdout: btc+eth-ensemble

Run once on 653 daily bars from 2025-01-01, with 10 bps per side in costs. The candidate and the three conditions were fixed before the holdout was read (`docs/research/preregistration-portfolio-holdout.md`).

**Confirmed**: holdout Sharpe is positive: yes; holdout drawdown is no worse than the 50/50 buy and hold's: yes; pooled alpha t against that benchmark is at least 2: yes.

| measure | btc+eth-ensemble | 50/50 buy and hold | incumbent sma100+voltarget |
|---|---|---|---|
| Sharpe (annualised) | 0.5674 | 0.08056 | 0.3445 |
| max drawdown | 0.2071 | 0.6002 | 0.2532 |
| CAGR | 0.1034 | -0.09837 | - |

Alpha t against the benchmark: holdout only 0.93, pooled over the whole history 3.94. The incumbent column is a comparison, not a test: its own holdout was spent earlier. A holdout of this length can only detect a large difference, so it cannot say whether the candidate beats the incumbent.
