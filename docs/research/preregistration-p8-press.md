# Pre-registration: P8, pressing the size when ahead (trials 73 and 74)

Written and committed **before** any P8 item was run. Date: 2026-10-20. Follows the corrected allocator (`docs/research/results/prop-allocator.md`), where about half of all attempts at a safe size neither pass nor fail within a year, and the owner's choice to pursue raising the pass rate.

## Why this and not more of P6

P2 scales the position **down** as equity approaches the floor and when volatility is high, and P6 tried to cap size by recent loss. Nothing scales **up**. The picked size for the crypto trio is 0.75 of the strategy, so there is room: when the account is ahead, the cushion above the floor is larger than the daily cap many times over, and a breach needs several bad days in a row. Pressing the size back to 1.0 (unlevered) while ahead should shorten the time to the target for the same floor, at the price of larger swings.

## Items (one trial each)

1. `press-2` (trial 73): in every phase and in the funded year, multiply the position by 1.3333 (so the picked 0.75 becomes 1.0, unlevered) on days when equity is at least 2% above the phase's starting balance; otherwise leave it as it is. The P2 floor-sizer and daily guard remain on and act after it.
2. `press-4` (trial 74): the same with a 4% cushion.

Inputs, costs and data are those of P6 and the allocator: the crypto trio at 0.75x, 30 bps per side, Binance funding charged, hourly lows for the cap and floor, the guard's hourly fill deciding, scored on the owner's 32-cell decision sub-family (no time limit, static floor) by weak quartile. The 2025+ data is read by the simulator as in every prop report (descriptive).

## Decision rule

An item is adopted only if both hold on the hourly-fill bound against the baseline (the trio at 0.75x with both P2 layers): the weak-quartile P(pass within a year) rises by at least 0.03, and the weak-quartile survival of the funded year does not fall by more than 0.05. If neither item is adopted, nothing changes. Trial count for the Deflated Sharpe elsewhere becomes 74.

## What this cannot show

A press adds risk exactly when the account is least in need of it; a result that raises the pass rate and lowers survival is not adopted by the rule, and the rule gives survival a small tolerance only. The sample has about seven independent years and three regimes, so a gain of a few points is within the noise the register already records (item 13). Nothing is tuned on the result; the cushions are fixed above.
