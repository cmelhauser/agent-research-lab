# Is the acceptance bar right?

Question: are Deflated Sharpe ≥ 0.95 and `fold_win_share ≥ 0.7` the right bar for a two-year validation window at this trial count? The simulations are in `docs/research/results/acceptance-thresholds.md` (regenerate with `lab research thresholds`; code in `lab/research/thresholds.py`, tested). They use the real gate's Deflated Sharpe code path, fat-tailed returns, and the real BTC path for the fold test.

## Answer

**No, neither is right as written, but for different reasons.**

1. **Deflated Sharpe ≥ 0.95 is stricter than the 5% error rate it is meant to deliver.**
   - With 170 trials and 2 years, a strategy needs a true Sharpe of about **3.8** to pass 80% of the time. A true Sharpe of 2 passes 8% of the time; a true Sharpe of 1 passes essentially never.
   - Its false-positive rate is about **0%**, not 5%. Best-of-170 skill-free strategies were accepted in 0 to 0.5% of runs. The gate stacks two conservative steps: the hurdle is already the *expected maximum* of N unskilled trials, and then 95% confidence is demanded above it.
   - A cut-off calibrated to a **5% false-positive rate** is about **0.72 to 0.75**. At that cut-off, true Sharpe 2 passes 36% and true Sharpe 3 passes 85%.
2. **No cut-off fixes the real problem, which is too little data.** Evidence grows as Sharpe × √years. Years of data needed for 80% power at the calibrated cut-off:

   | true annual Sharpe | 10 independent trials | 170 independent trials |
   |---|---|---|
   | 1.0 | 9 years | 17 years |
   | 1.5 | 4 years | 7.5 years |
   | 2.0 | 2.5 years | 4.5 years |

   A two-year window can certify only an extraordinary strategy. The 1.83 Sharpe the trained agents showed on validation is consistent with a true Sharpe anywhere from near 0 to 3, so the window can neither confirm nor reject them.
3. **`fold_win_share` measures beta to a rally, not skill.** Against always-long BTC in 2023-24, a simulated strategy with zero skill and full BTC exposure passes 16% of the time, while one with a true Sharpe of 1 and no BTC exposure passes 4%. Position scale can't change it, which is why four trials of sizing work left it fixed.
4. **Trial count matters less than it looks.** Going from 10 to 170 independent trials raises the required Sharpe from 3.0 to 3.8, because the penalty grows with log N. Measured correlation between the 18 family strategies is 0.41 (about 3 independent), but between the 27 baseline signal variants it is only 0.06, so honest counting does not shrink N much.

## Adopted: the two-stage bar

Adopted by the project owner and implemented for the `ict-bot-v2` lineage (clone of `ict-bot-tuned`, started from its best-scoring commit). Stage A is the spec's four criteria; stage B is `lab/backtest/holdout.py` (`SCREEN_DSR`, `CERTIFY_DSR`, `CERTIFY_ALPHA_T`). Older lineages keep their original specs for the record. The text below is the reasoning and the exact thresholds.

## Recommended bar for a new lineage

Split the decision in two, because one two-year window cannot both guide training and certify.

**Stage A: in-loop screen** (validation 2023-24, scored every trial; its job is to rank and reject junk):
- `dsr ≥ 0.5`: the Sharpe at least beats what the whole search would produce by luck.
- `alpha_t ≥ 1.0`: beta-neutral alpha against buy and hold, replacing `fold_win_share`.
- `max_drawdown ≤ 0.20` and `trades ≥ 100`, unchanged.

**Stage B: certification** (`lab backtest accept` then the one-shot holdout; the evidence is validation plus the 2025-26 holdout, 3.75 years, then paper trading):
- Family-wide `dsr ≥ 0.75` (5% false-positive rate for best-of-170), pooled over all out-of-sample data.
- `alpha_t ≥ 2.0` pooled. The simulation shows 1.3% false positives for a zero-alpha strategy (Harvey, Liu and Zhu argue new discoveries should clear t ≥ 3 given how much gets tried).
- Probability of backtest overfitting below 0.2 and ablations as before (the PBO threshold was not simulated, so 0.2 stays until it is). Before the holdout may be read, the family-wide `dsr` must also reach the screening level of 0.5.
- Promotion to deployed needs forward paper-trading evidence (M8), since 3.75 years still only certifies a true Sharpe of about 2.3 or more.

**Cut N, not just the cut-off.** Pre-register one to three hypotheses per run instead of letting a builder tune freely. Ten independent trials need 4 years for a Sharpe-1.5 strategy; 170 need 7.5.

## Limits of this study

- The simulation assumes independent bars. Volatility clustering and autocorrelation would make real evidence weaker.
- The calibrated cut-off is for a best-of-170 pool of skill-free strategies with correlations 0 to 0.9; a different search shape needs re-calibrating.
- Probability of backtest overfitting and ablations were not simulated.

## Sources

- Bailey and López de Prado, "The Deflated Sharpe Ratio" (Journal of Portfolio Management, 2014): [SSRN](https://papers.ssrn.com/abstract=2460551).
- Bailey, Borwein, López de Prado and Zhu, "Pseudo-Mathematics and Financial Charlatanism" (minimum backtest length): [eScholarship](https://escholarship.org/content/qt4hn4t174/qt4hn4t174_noSplash_2bb6c5b6dbbb66bcadbc3d0a05e3af6b.pdf).
- Harvey, Liu and Zhu, "... and the Cross-Section of Expected Returns" (t ≥ 3.0): [NBER](https://nber.org/papers/w20592).
- Harvey and Liu, "Backtesting" (Sharpe haircut, non-linear): [paper](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF).
- The minimum-backtest-length rule of thumb, roughly 2 ln N / Sharpe² years, is recalled from memory and was not checked against the paper; the simulation is the evidence used here.
