# Pre-registration: a no-trade band to cut trading costs

Written and committed on 2026-10-18, **before** any banded strategy is run. The owner asked what the strategies would cost at Coinbase's retail fees. The capital-by-fee scenarios (planned as `coinbase-costs.md`, never written; the fee-sensitivity table in `docs/research/results/hypothetical-ensemble.md` is the nearest result) show fees of 3 to 5 points of CAGR at 40 to 65 bps per side, because the volatility-targeted strategies adjust their position every day (about 5 to 14 times capital per side per year). Most of those adjustments are small. This study asks whether skipping the small ones keeps the return and cuts the cost. It is an execution change, not a new signal.

## What is tested (one trial, total 53)

`btc+eth-ensemble` (the shadow candidate: half the capital in BTC and half in ETH; per coin the mean of the SMA 50/100/150/200 indicators times the 40% volatility target) with a **no-trade band** on each coin's position: the target position replaces the current one only if (a) either of them is zero (entries and exits are never delayed), or (b) the target differs from the current position by at least **10% of the current position**; otherwise the current position is kept. Fills at the next open, as in the backtest engine. The band, the 10% size and the rule are fixed here and not tuned.

## Data and costs

Coinbase BTC-USD and ETH-USD daily bars, **2019-06-01 to 2024-12-31** (`split.training`), the same dates for both versions. **The 2025+ data is not read** until the one-shot step below. Two cost cases are run, both fixed now: **10 bps per side** (5 fee plus 5 slippage, the lab's main case) and **60 bps per side** (50 fee plus 10 slippage, about Coinbase Advanced's entry taker fee, from secondary sources and not verified).

## Decision (fixed now)

The band is **supported** only if all three hold on the pre-2025 window:
1. at 60 bps per side, the banded version's Sharpe is **at least** the unbanded version's;
2. the banded version's turnover (sum of absolute position changes per year) is **at most half** of the unbanded version's, at either cost;
3. at 10 bps per side, the banded version's Sharpe is **not more than 0.05 below** the unbanded version's.

If it is supported, it is run **once** on 2025-01-01 to the latest closed day with the same three conditions (`lab research band-holdout --confirm-one-shot`, refuses a second run). If that also holds, the band is *recommended* to the owner as the execution rule for any real pilot and for the shadow paper account; nothing changes automatically, and the paper accounts keep their current logic until the owner agrees.

## What this cannot show

A band can delay an exit slightly inside a trend (the exit itself is never delayed, but a partial reduction can be). Daily bars and one window cannot show that the band helps in a different regime, and the 60 bps case is an assumption about fees, not a measurement. The result applies to the shadow candidate; the incumbent and `dollar-weak` use the same sizing and would be expected to behave alike, but that is not tested here.
