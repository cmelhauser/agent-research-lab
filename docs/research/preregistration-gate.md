# Pre-registration: clustering the agents and learning when to trust each cluster (trials 75 to 77)

Written and committed **before** any gate result was computed. Date: 2026-10-20. The owner asked to use every agent, including those that did not earn a place on their own, to cluster them by when they work, and to use machine learning to decide when each cluster should be trusted. This is a mixture-of-experts gate over the lab's agents.

## What the lab already knows about this idea

Selecting experts by their own recent performance is the most overfitted step in quantitative research: the sweep refuted dynamic model averaging (medium confidence) and meta-labelling (high), the ensemble studies found that picking agents on development data did not survive holdouts (nfci-easing, the four third-batch joiners), and every extra choice below is a trial. So the study is built to make a false positive expensive: all steps are walk-forward, the null is a timing placebo, and the equal-weight mix of all agents is a baseline the gate must beat, not only the current swarm.

## The pool

Every agent with a daily return series over 2019-06-01 to 2024-12-31 on common calendar days, cut with `split.training` (no 2025+ data): the incumbent, the shadow candidate, `dollar-weak`, `nfci-easing`, the squeeze breakout, the first batch (rotation, macro risk-on, liquidity, dip-buy), the third batch (macro filters, USDC and GBTC filters, `xrp-trend`, `three-coin`), the three ETF sleeves, and the two analog agents. SOL agents are left out (they start in 2021). Duplicates are dropped by name. Returns are the agents' own backtests at 10 bps per side.

## The gate

Everything below is recomputed every 60 days from data before that date only, on an expanding window with at least 365 days of history; the evaluation window is **2021-01-01 to 2024-12-31**.

1. **Clusters.** Hierarchical (average linkage) clustering of the agents on the distance sqrt(0.5 x (1 - correlation)) of their daily returns, cut into **4** clusters. A cluster's return is the equal-weight mean of its members. Within a cluster agents are equal-weighted.
2. **State features**, all known at a day's close: BTC 20-day and 60-day return, 20-day realised volatility, the ratio of 20-day to 120-day volatility, the drawdown from the 100-day high, and the 20-day mean return of the equal mix of all agents.
3. **Weights**, decided at the close of day t - 1 for day t: cluster weight = 0.5 x equal + 0.5 x the variant's trust weight, where the trust weight is the positive part of the variant's score normalised to sum to one (equal if no score is positive). The three variants differ only in the score:
   - `gate-trailing` (trial 75, no machine learning): each cluster's trailing 60-day Sharpe ratio.
   - `gate-ridge` (trial 76): a ridge regression (penalty 10 on standardised features) of each cluster's next 5-day return on the state features, trained on rows whose 5-day target is already known.
   - `gate-boost` (trial 77): the same target with 50 boosted depth-1 trees (stumps), shrinkage 0.1.
4. **Cost.** 5 bps for each unit of change in an agent's weight from one day to the next, on top of the agents' own costs.

Nothing is tuned: the cluster count, window lengths, penalty, tree count and the 0.5 blend are fixed here. Trying others would be new trials.

## Baselines and the rule

Baselines on the same days: `swarm-4` (the current swarm: incumbent, shadow, `dollar-weak` and the ETF sleeves, equal votes), `all-agents` (every agent equal weight), and the candidate. A variant **earns the swarm's trust** only if all three hold: (a) it meets the replacement rule against `swarm-4` (probability its Sharpe is higher at least 0.8, drawdown no larger, Deflated Sharpe at least 0.75 at **77 trials**) or the risk-reducer rule; (b) its Sharpe is higher than `all-agents`; (c) a timing placebo gives p <= 0.05, where the placebo permutes the order of the variant's weight vectors in time 500 times and asks how often the shuffled Sharpe is at least the real one. If a variant passes, a one-shot 2025+ holdout is pre-registered separately before anything else; if none passes, the swarm keeps equal votes.

## What this cannot show

Four years of evaluation, a handful of regimes, and a pool that was itself filtered by earlier studies (agents that survived got more attention). A gate that wins here may be fitting regimes that will not return; a gate that loses has not shown that no gate can work, only that these fixed choices do not.
