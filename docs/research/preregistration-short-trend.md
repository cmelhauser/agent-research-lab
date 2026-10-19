# Pre-registration: the short-side trend rule (milestone P3)

Written and committed on 2026-10-18, **before** the rule was run. Follows `docs/PLAN-prop.md` and the P2 result (`docs/research/preregistration-prop-layers.md`). Evaluations reward absolute return in both directions and perpetual futures allow shorts; every trend rule in the lab so far has been long or flat. This study asks whether the same trend signal, allowed to go short, is a better base strategy for a funded account than the long/flat shadow candidate. One new trial: the total becomes **56**.

## The rule (fixed now, not tuned)

`short-trend`: per coin, the shadow candidate's indicator `m` is the mean of the four SMA 50/100/150/200 trend indicators (each 1 when the close is above its average, else 0), so `m` takes the values 0, 0.25, 0.5, 0.75, 1. The candidate's position is `m × e`, where `e` is the 40% volatility-target exposure capped at 1. The short-side rule's position is **`(2m − 1) × e`**: fully long when every average says up, fully short when every average says down, and smaller in between; it is never flat except at `m = 0.5`. Half the capital on BTC and half on ETH, as for the candidate. Fills at the next open, 5 bps fee plus 5 bps slippage per side (10 bps, the lab's main case) with a 30 bps check, and **perpetual funding charged**: a long pays and a short receives the Binance USD-M funding rate of its coin at each funding time (Binance archive, `binance/um/funding/{BTC,ETH}USDT`, used point in time through the engine's funding input). Spot has no funding; the long/flat candidate is recomputed on the same bars with funding charged on its long days too, so the comparison is between two perpetual strategies.

## Data

Coinbase BTC-USD and ETH-USD daily bars (the signal and the fills), Binance funding for both coins, **2020-01-01 to 2024-12-31** (the first full year of funding history for both coins; `split.training` cuts the holdout). The 2025+ data is not read until the one-shot step.

## Decision (fixed now)

`short-trend` **earns a place** only if all three hold on the pre-2025 window:

1. its Deflated Sharpe at 56 trials is at least **0.75** (the usual entry bar);
2. at 30 bps per side, run through the challenge simulator with both P2 layers on the owner's decision sub-family (no clock, static floor, 32 cells), its weak-quartile pass rate is **no lower** than the recomputed candidate's and its weak-quartile funded survival is **no lower** than the candidate's;
3. its maximum drawdown is **no larger** than the recomputed candidate's.

If it earns a place it is run **once** on the 2025+ holdout (`lab research short-trend-holdout --confirm-one-shot`, refuses a second run) with the same three conditions judged on the holdout window (the Deflated Sharpe condition replaced by a positive holdout Sharpe, as in the other holdouts). If that also holds, `short-trend` is *recommended* to the owner as the base strategy for the pilot plan; nothing changes in the paper accounts without the owner's go-ahead. If it fails either stage, the long/flat candidate stays the base and the result is reported.

## What this cannot show

Shorting a trending asset class over a window that contains the 2020-21 bull market is a known handicap, so a negative result here says little about bear-market regimes beyond 2022; a positive result could still come from 2022 alone, which the yearly table will show. Funding is charged from the archive, but a firm's own funding and borrow terms differ. Five years and two coins.
