# Pre-registration: one-shot holdout of btc+eth-ensemble

Written and committed before any code that reads the 2025+ holdout was written for this candidate. Date: 2026-10-16. The study this follows is `docs/research/results/portfolio-study.md` (pre-2025 data only, pre-registered in `docs/research/preregistration-portfolio.md`).

**Candidate (fixed):** `btc+eth-ensemble`: half the capital in each of BTC-USD and ETH-USD (Coinbase daily bars); on each asset the position is the mean of the SMA 50, 100, 150 and 200 trend indicators times the 40% annualised volatility target (30-day realised volatility, capped at 1); long or flat only; decisions at each daily close, fills at the next open; 5 bps fee plus 5 bps slippage per side; daily returns of the two legs averaged (rebalancing between the legs assumed free).

**Benchmark:** a 50/50 BTC and ETH buy-and-hold portfolio, daily rebalanced, no costs. This is the portfolio's natural benchmark; it replaces "BTC buy and hold" because half of the candidate is ETH.

**Test:** run once with `lab research portfolio-holdout --confirm-one-shot` from 2025-01-01 to the latest closed day, with the pre-2025 history as warm-up. The command refuses a second run.

**Confirmed only if all three hold:**
1. The candidate's holdout Sharpe is positive.
2. Its holdout maximum drawdown is no worse than the benchmark's.
3. Its alpha t-statistic against the benchmark, pooled over the whole history (2016-05 to the end of the holdout), is at least 2.0.

**Reported but not part of the verdict:** the incumbent `sma100+voltarget` on BTC over the same holdout dates (its holdout was already spent, so this is a comparison, not a test), and the candidate minus incumbent Sharpe and drawdown.

**What a result can and cannot say.** The holdout is under two years, so only a large difference is detectable. "Confirmed" means the candidate did not break out of sample and kept its risk reduction; it does not prove an edge, and it does not prove the candidate is better than the incumbent. "Not confirmed" on conditions 1 or 2 is meaningful; on condition 3 alone it is weak evidence. The result is reported as it comes, and the candidate is not changed afterwards to improve it.

**Next step either way:** a shadow paper account runs alongside the incumbent's for four to eight weeks before any real money is discussed.
