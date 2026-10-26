# Pre-registration: revisiting the ICT idea with the audit's fixes (trials 96 to 125)

Written and committed 2026-10-26 **before** any variant was run. It answers the audit in `docs/research/rejected-revisit.md`: the ICT detectors and the engine are correct, but the timeframe scan charged a round trip on every event, tested one sign, and only on BTC; the acceptance gate counted resizing as trades and a trial count of 162 that included 135 correlated scan tests. Here every variant is a **held position** run through the real engine, both signs, BTC and ETH, with the trial count and its correlation reported.

## Data and window

Binance spot BTCUSDT and ETHUSDT, hourly bars resampled to 4h and 1d (`lab.research.timeframe.resample_bars`), data known before 2025-01-01 (`split.training`). **The 2025+ data is not read.** Costs: 5 bps fee plus 5 bps slippage per side, engine fills at the next open.

## The 30 variants (fixed now; ICT parameters are the detector defaults unless stated)

Positions are long or flat (no shorting; a US spot account), decided at a bar's close.

* **A. State signals as held positions (16).** Signal `trend` (market structure: long while the trend is +1) and signal `range` (long while the close is in discount, below the middle of the dealing range), each with sign +1 and the **reversal** (long while the trend is -1, or in premium), on 4h and 1d, on BTC and ETH: 2 x 2 x 2 x 2.
* **B. Higher-timeframe filter on the existing trend rule (4).** The shadow rule's averaged-trend-times-volatility-target position on daily bars (`ensemble_rule`) multiplied by (i) the daily ICT `trend` being +1, or (ii) the daily ICT `trend` not being -1, on BTC and ETH. Baseline for comparison: the unfiltered rule (not a trial).
* **C. Wider swings (8).** The `trend` state with swing width left = right = 8 and 13 (the default is 2) on 4h and 1d, on BTC and ETH, sign +1.
* **D. Killzones (2).** On hourly bars, long while the hourly ICT `trend` is +1 **and** the bar's open is inside a killzone (London, New York morning, New York afternoon, Asia), flat otherwise; BTC and ETH.

## Decision (fixed now)

For each variant: annualised Sharpe, maximum drawdown, alpha t against buy and hold, correlation of daily returns with the candidate `btc+eth-ensemble`. The **Deflated Sharpe** uses the variants' own Sharpe variance (floored at 1/T) and an **effective** trial count `rho + (1 - rho) * 30` from the measured mean pairwise correlation of the 30 daily return series, reported with the plain count of 30.

A variant **joins** the swarm's candidates only if all hold: Deflated Sharpe at least **0.75**; Sharpe at least buy and hold's; maximum drawdown at most half of buy and hold's; correlation with the candidate at most **0.85**; and, for group B, a Sharpe above the unfiltered rule's. Anything short of that is "not shown", and the 2025+ data stays unread unless a variant joins (a one-shot holdout command would then be pre-registered separately).

## Also reported (descriptive)

Exposure and trades (material changes only) per variant; the same table at 20 bps a side; the `acceptance.py` re-score of `ict-bot-v2` with the corrected trade count (51 trades, not 102: it fails the 100-trade gate on a correct count, and its exposure is 99.8%, so it is close to buy and hold with brief exits).

## What this cannot show

ICT concepts have many free parameters; the 30 variants are a small sample of them and a pass would be one of 30 draws. A fail does not prove no ICT edge exists, only that these held-position forms do not clear the bar after realistic costs.
