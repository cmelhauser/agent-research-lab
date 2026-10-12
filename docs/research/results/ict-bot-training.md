# ICT bot training run: findings

Run `4f462bf4` of `/train-agent ict-crypto-bot` (branch `train/ict-crypto-bot`), scored by the locked eval suite on the validation period (2023-01-01 to 2025-01-01, 4h BTC bars, 10 bps per side). The holdout (2025 on) was never read.

**Result: acceptance criteria not met.** Eight trials, stopped by the plateau rule. Three of four criteria pass; the Deflated Sharpe, the one that matters most, reached 0.44 against a required 0.95. No red-team review was run because the last eval failed, and the agent was not promoted.

| Trial | Change | DSR | Annual Sharpe | Max DD | Trades | Folds won |
|---|---|---|---|---|---|---|
| 1 | Baseline: follow every break of structure for 12 bars | 0.005 | 0.08 | 0.592 | 389 | 0.00 |
| 2 | Follow market-structure trend, size inversely to ATR | 0.014 | 0.35 | 0.095 | 4385 | 0.25 |
| 3 | No-trade band to cut cost drag | 0.096 | 0.99 | 0.084 | 199 | 0.25 |
| 4 | Scale in only on pullbacks into the OTE zone | 0.115 | 1.11 | 0.028 | 209 | 0.25 |
| 5 | Causal expanding-quantile volatility damper | 0.138 | 1.19 | 0.028 | 209 | 0.25 |
| 6 | **De-noise structure with 5-bar swing pivots** | **0.439** | **1.83** | 0.038 | 102 | **0.75** |
| 7 | Damp size against a 1000-bar EMA bias | 0.010 | 0.26 | 0.025 | 97 | 0.25 |
| 8 | Revert trial 7 | 0.437 | 1.83 | 0.038 | 102 | 0.75 |

Criteria: DSR ≥ 0.95, max drawdown ≤ 0.20, trades ≥ 100, folds won ≥ 0.70.

## What it means

- **The best trial was the one that fixed the detectors, not the sizing.** Four rounds of sizing changes left folds won at exactly 0.25, because the fold test compares Sharpe ratios, which sizing can't change. Cleaning up the swing pivots that every ICT detector rests on moved it to 0.75 and nearly doubled the Sharpe.
- **A broad plateau on development data didn't generalise.** Trial 7's overlay looked better on development data and collapsed on validation (Sharpe 1.83 to 0.26). This is recorded in `agents/ict-crypto-bot/notes/rounds.md`.
- **This is not an edge that beats buy and hold.** The validation period was a strong bull market: buy and hold returned +466% with a 30% drawdown and a Sharpe of 2.07. The trained strategy is a low-exposure one (mean position 0.01, drawdown 3.8%) that returned about +9% with a Sharpe of 1.83. It is a risk-managed strategy, not a better one, and the "folds won" criterion compares Sharpe, not return.
- **The Deflated Sharpe bar rises with every trial.** With 4,385 validation bars and 170 counted trials (162 research tests plus the agent's own), clearing 0.95 needs roughly double trial 6's per-period Sharpe. The passing configuration also sits close to two edges (102 trades against a floor of 100, folds won 0.75 against 0.70).
- **The validation period is not pristine**: the M5 timeframe scan saw it. Only the 2025 holdout is untouched.

## Next decisions (yours)

- Another run needs a budget decision: all 8 iterations are used.
- The holdout has not been run. It should be run once, and only for a candidate that passes the criteria and the red-team review.
- Not yet built: the probability-of-backtest-overfitting check across all trials (it needs per-trial return series stored), and the ablation that removes the ICT layer or the volatility layer to show each one helps.
