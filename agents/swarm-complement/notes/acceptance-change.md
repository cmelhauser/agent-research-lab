# Acceptance change (2026-10-20)

The first acceptance bar was complement_score >= 0.05, where the score was the change in the gate's Sharpe when
the agent was added to the pool. Six rounds raised it from -0.109 to 0.037 (round 4) and stopped on plateau.

Afterwards the noise floor was measured: adding a zero-return or pure-noise agent to the pool moved the gate's
validation Sharpe by -0.10 to +0.42, because any new column changes the gate's clusters. The score therefore
measured the gate's sensitivity, not the agent. The harness was replaced by a fixed-weight, volatility-scaled mix
with a placebo floor; on that metric round 4 adds +0.142 Sharpe against a placebo 95th percentile of +0.141, so
marginal value cannot be shown on two validation years (a confirmed good agent, dollar-weak, adds +0.064).

With the owner's agreement the acceptance bar is now structural (max_corr <= 0.6, own_sharpe >= 0,
down_trend_sharpe >= 0, trades >= 30); marginal value is to be confirmed on forward data only. The round-4
strategy (commit af19dc9) is restored as the candidate because rounds 5 and 6 were worse. The changed bar was
chosen after seeing the round results, which is a goalpost move and is recorded here as such.
