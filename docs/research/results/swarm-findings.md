# Swarm findings: ICT bot, four agents

Parent `ict-crypto-bot` and three clones (`ict-bot-liquidity`, `ict-bot-regime`, `ict-bot-tuned`) were each trained with `/train-agent` against the same locked eval suite, on the validation period (2023-01-01 to 2025-01-01, 4h BTC bars, 10 bps per side). The 2025 holdout was never read.

**Result: nothing passed, and nothing was promoted or run on the holdout.** Every run stopped on the plateau rule. Deflated Sharpe is the binding criterion everywhere (0.95 required).

| Agent | Idea | Trials | Best DSR | Annual Sharpe | Max DD | Trades | Folds won |
|---|---|---|---|---|---|---|---|
| ict-crypto-bot | market-structure trend, ATR sizing, no-trade band, de-noised swings | 8 | 0.439 | 1.83 | 0.038 | 102 | 0.75 |
| ict-bot-tuned | same, refactored into drop-able layers with ablations | 3 | 0.444 | 1.83 | 0.038 | 102 | 0.75 |
| ict-bot-regime | higher-timeframe bias, GARCH/volatility sizing, ICT only for timing | 3 | 0.075 | 0.95 | 0.049 | 112 | 0.50 |
| ict-bot-liquidity | sweep, then market structure shift, then FVG/OTE entry | 4 | 0.019 | 0.45 | 0.137 | 129 | 0.00 |

## Family-wide gates (`lab backtest accept`, dry run)

Counted over every evaluation of every family member plus the 162 research trials:

| Gate | ict-bot-tuned | ict-crypto-bot |
|---|---|---|
| Passed in-loop criteria and red-team review | fail | fail |
| Deflated Sharpe ≥ 0.95 | fail: 0.378 over 176 trials | fail: 0.428 over 180 trials |
| Probability of backtest overfitting < 0.2 | fail: 0.41 | fail: 0.51 |
| Every layer helps when removed | fail: `no_ote`, `no_vol_target` and `no_regime` did not make it worse | fail: no ablations defined |

## What it means

- **The only agents near the bar are the two sharing one core idea** (de-noised market-structure trend with cost-aware sizing). Both have a Sharpe of 1.83 on validation, but buy and hold had 2.07 in that bull market, and the strategy's return was far smaller (low exposure). They are risk-managed, not better.
- **The overfitting evidence is consistent.** Probability of backtest overfitting of 0.41 to 0.51 means the in-sample winner ranks no better than the median out of sample. Two detector-parameter changes that improved development Sharpe lowered validation Sharpe, and one parameter was a knife-edge rather than a plateau. Several of the tuned strategy's layers don't earn their place.
- **The sequence strategy (liquidity) did not work.** Composing sweep, then structure shift, then FVG entry produced a losing strategy at first (Sharpe -0.40) and a modest winner after the entry funnel was widened (+0.45), with no fold wins.
- **`fold_win_share ≥ 0.7` may be at odds with the goal for flat-most-of-the-time strategies.** It asks for a better Sharpe than always-long BTC in 3 of 4 folds of a rally. Scaling a position cannot change it. Worth reviewing the criterion before another run.
- **The clones needed ~3 builder rounds each; more rounds are unlikely to help.** Reaching 0.95 from 0.44 needs a genuine increase in per-period Sharpe, not a tuning gain, and every extra trial raises the bar.

## Follow-up: the same strategy under the two-stage bar (`ict-bot-v2`)

`ict-bot-v2` started from `ict-bot-tuned`'s best commit with the stage A criteria (`dsr >= 0.5`, `alpha_t >= 1`, drawdown <= 20%, trades >= 100). Baseline: `dsr` 0.427, `alpha_t` 2.00, drawdown 3.8%, 102 trades. Three training rounds (deeper volatility damping, a multi-swing trend vote, a premium/discount filter) left `dsr` at 0.426 to 0.428 and the run stopped on plateau; the builders judged sizing and swing-size changes exhausted. Stage B dry run on the final code: family-wide `dsr` 0.396 over 184 trials (screen 0.5), probability of backtest overfitting 0.52 (need below 0.2), and `no_ote`, `no_vol_target` and `no_regime` do not make it worse when removed. Nothing is a candidate for the holdout, which stays unread.

The strategy's alpha against buy and hold is real on validation (t = 2.0), but the evidence is too thin to separate it from the luck of a 184-trial search, as the simulations in `docs/research/acceptance-bar.md` predicted.

## Follow-up: an ensemble of the lineage's strategies (`ict-bot-v3`)

Hypothesis: the best trend strategy and the best regime and liquidity strategies have low return correlation on development data (0.62, 0.09, 0.03 against the trend strategy), so an inverse-volatility blend should raise the Sharpe without any retuning. Result: no. The blend scored `dsr` 0.269 (validation Sharpe 1.56 against 1.83 for the trend strategy alone), cutting turnover from 4,385 to 340 trades changed nothing (0.268), and a third round found no defensible change. `alpha_t` 1.7, drawdown 4.5% and trades pass; `dsr` 0.27 against the 0.5 screen fails. The development-period diversification gain (Sharpe 1.68 vs 1.55) did not carry to validation, the same dev-to-validation gap seen in the earlier rounds. Holdout unread.

## Process notes

- A strategy using `from __future__ import annotations` with `@dataclass` crashed the scorer (exit 2, no scorecard) while passing development checks. Fixed in the scorer, with a regression test.
- The first swarm attempt exported `LAB_DATA_DIR` into sessions, so the commit gate's tests wrote three fixture rows into the real data store. The tests now ignore that variable, `scripts/check.sh` unsets it, and the three rows were removed after a backup.
- A headless run that allowlists only relative `.venv/bin/python` commands has its builder's absolute-path and `cd` commands denied, so it stops after 0 rounds; the allowlist now also covers `cd`, `ls`, `cat`, `head`, `tail`, `wc` and the worktree's absolute interpreter path.
- Runs that wait on a builder subagent were cut off after 600 seconds in headless mode; relaunching with `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` fixed it, and one run was resumed from its open ledger run.

## Decisions for the owner

1. Is Deflated Sharpe ≥ 0.95 with `fold_win_share ≥ 0.7` the right bar? Simulated in `docs/research/acceptance-bar.md`: no, a two-stage bar is recommended. Adopting it starts a new lineage.
2. ~~Whether to start a new line of work with new signal sources.~~ Done for Binance funding, open interest, positioning, taker flow and basis: no confirmed signal (`derivs-signals.md`, `derivs-confirmation.md`), so no new agent was trained.
3. Which results branches to merge into `main`.
