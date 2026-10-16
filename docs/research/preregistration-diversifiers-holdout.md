# Pre-registration: one-shot holdout of the three diversifier sleeves

Written and committed before any code that reads the 2025+ data for these sleeves was written. Date: 2026-10-16. The study this follows is `docs/research/results/diversifiers-study.md` (pre-2025 data, pre-registered in `docs/research/preregistration-diversifiers.md`). **Caveat stated up front:** a research subagent looked at ETF prices through 2026-09 (including the 2025-26 crash) before the sleeves were chosen, so this holdout is partly contaminated by that look; it is the best test available, not a clean one.

## What is tested

`defensive-trend`, `faber-4` and `managed-futures`, exactly as defined in the pre-2025 study and unchanged (200-day rule with T-bills as the fallback, signals acted on a trading day later, 10 bps per side; DBMF held), run over all history from 2019-06-01 (so they have their warm-up) and judged from **2025-01-01 to the latest closed day**. The crypto bucket is the equal-weight average of `btc+eth-ensemble` and `dollar-weak` (their own holdouts are already spent and known).

## Confirmed, per sleeve, only if both hold

1. Its holdout Sharpe is positive.
2. The correlation of its weekly returns with the crypto bucket's over the holdout is at most **0.35** (the diversifier property has to hold out of sample).

## The ensemble check (a decision on the set)

The equal-weight ensemble of the crypto bucket and every **confirmed** sleeve (as in the pre-2025 study) passes only if its holdout maximum drawdown is **no larger than the bucket's** and its holdout Sharpe is **not more than 0.25 below** the bucket's. If it passes, the confirmed sleeves are recommended to the owner as simulated paper accounts (the owner decides; none is added automatically). If no sleeve is confirmed, or the check fails, nothing is recommended and the result is reported.

## Reported but not part of the decision

Each sleeve's holdout maximum drawdown and CAGR, its holdout correlation with the 50/50 BTC and ETH buy and hold, and the bucket's and ensemble's holdout figures.

## One shot

The command `lab research diversifiers-holdout --confirm-one-shot` runs once and refuses a second run. The sleeves are not changed afterwards to improve the result, and the 2025+ data is spent for them.

## What a result can and cannot say

Under two years, one crash and a partly contaminated choice. A hedge that held up in 2025-26 may not in the next crash, and one that failed here may have been fine in another regime. "Confirmed" means the sleeve stayed positive and stayed uncorrelated in this window, not that it will hedge.
