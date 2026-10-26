# Pre-registration: P6, cap-aware sizing and simplification

Written and committed on 2026-10-19, **before** any of the four items was run. Follows `docs/PLAN-prop.md` section 7a and the assumptions register. The review showed that the binding requirement is the one-day loss against a daily cap measured intraday, and that the P2 guard's result depends on where its flatten fills. These four items are sized and judged against that, with the pessimistic fill bound deciding. Four trials: **58 to 61**.

## Common setup

The crypto trio (equal thirds of `sma100+voltarget`, `btc+eth-ensemble`, `dollar-weak`) and, for item 3, the shadow candidate alone; Coinbase daily bars with the hourly worst point from Coinbase BTC and Binance ETH hourly bars (composite strategies take the held-weighted mean of their legs' hourly worst, the correction in the register); 30 bps per side; perpetual funding charged at the Binance rates on the long side; the P2 guard kept as a backstop. Scored on the owner's decision sub-family (32 no-clock, static-floor cells) with **both guard fills reported**: optimistic (at the trigger plus 10 bps) and pessimistic (at the day's worst hourly point plus 10 bps). The full 2019-06 to 2026-10 history is used, as in P1 and P2 (the strategies' holdouts are spent; the sizing rules have no fitted parameter).

## The four items (fixed now)

1. **Cap-aware sizing** replaces the fixed 0.75x size: on each day the position is the strategy's own (1x) position times `min(1, 0.8 × cap ÷ L_t)`, where `L_t` is the largest one-day loss (hourly worst) of the strategy at 1x over the trailing 250 days, known at the start of the day; with fewer than 60 days of history the position is zero. The constant 0.8 is fixed here.
2. **Per-coin caps:** item 1 applied to each coin's leg separately with that coin's own `L_t`, the legs then averaged.
3. **Signal simplification:** the shadow candidate alone under items 1 and 2, against the trio under items 1 and 2.
4. **Weekly decisions:** the trio under items 1 and 2 with positions changed only on the first trading day of each week (the signal still read daily; the position held through the week); turnover reported.

## Decision (fixed now)

Each item is **adopted** only if, on the decision sub-family at 30 bps with funding charged, its **pessimistic-bound** weak-quartile funded survival is higher than the baseline's (the trio at 0.75x with both P2 layers, recomputed with the corrected intraday worst) and its pessimistic-bound weak-quartile pass rate is not more than 0.05 below the baseline's. Item 3 adopts the shadow alone only if it is not worse than the trio on both pessimistic figures. Item 4 is adopted only if it also passes the same test against item 2. The optimistic bound is reported but does not decide. Whatever is adopted becomes the configuration the pilot plan describes; nothing changes in the paper accounts without the owner's word.

## What this cannot show

The hourly worst point is still coarser than a tick path, so even the pessimistic bound understates gaps within an hour; firm execution is not modelled; 250 days of history can miss a larger loss than any seen. Cap-aware sizing trades time to the target for survival, and the time is reported so the owner can judge it.
