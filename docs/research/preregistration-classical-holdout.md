# Pre-registration: one-shot holdout of a classical trend rule

Written and committed before the 2025 holdout was read. The study this follows is `docs/research/results/classical-rules.md` (ten rules, 2015-07 to 2024-12).

**Candidate (fixed):** `sma100+voltarget`: long when the close is above its 100-day mean, sized to a 40% annualised volatility target (30-day realised volatility, capped at 1), long or flat only, decisions at each daily close, fills at the next open, 5 bps fee plus 5 bps slippage per side. It was the only one of the ten rules that cleared all three bars in the study.

**Test:** run once with `lab research classical-holdout --confirm-one-shot` on Coinbase daily BTC-USD from 2025-01-01 to the latest closed day, with the rule's history before 2025 as warm-up. The command refuses a second run.

**Confirmed only if all three hold:**
1. The candidate's holdout Sharpe is positive.
2. Its holdout maximum drawdown is no worse than buy and hold's.
3. Its alpha t-statistic against buy and hold, pooled over the whole history (training plus holdout), is at least 2.0.

**What a result can and cannot say.** The holdout is under two years, so only a large difference in Sharpe is detectable (about 3.8 true Sharpe at 80% power for a Deflated Sharpe bar over two years, per `docs/research/acceptance-bar.md`). "Confirmed" means the rule did not break out of sample and kept its risk reduction; it does not prove an edge. "Not confirmed" on conditions 1 or 2 is meaningful; on condition 3 alone it is weak evidence. Either way the result is reported as it comes, and the rule is not changed afterwards to improve it.

**Next step either way:** paper trading (M8) for four to eight weeks before any real money.
