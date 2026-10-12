# ict-crypto-bot rounds

Baseline: follow every break of structure for 12 bars (`tools/strategy.py`).

## Round 1

Hypothesis: the baseline's big gaps (max_drawdown=0.59 vs 0.20 limit,
fold_win_share=0.0 vs 0.70) come from fixed-size, fixed-duration
positions with no risk control -- every BOS is traded at full size for
exactly 12 bars regardless of how volatile the market is, so it
whipsaws through chop and takes the full brunt of every drawdown.

Change: `tools/strategy.py` now follows the ICT market-structure trend
(`features["trend"]`: +1/-1/0 from BOS/MSS, held until it flips) instead
of decaying each signal after a fixed hold, and sizes the position
inversely to ATR-as-a-fraction-of-price (`TARGET_VOL = 0.0015`), clipped
to [-1, 1]. This keeps risk per unit of exposure roughly constant and
scales back automatically in turbulent regimes, which is what actually
controls drawdown (position sizing dominates the size-invariant Sharpe
ratio here, since costs scale with the size change too). Tried adding a
premium/discount entry filter and a GARCH high-vol damper on top; both
hurt or were neutral on development data, so left out for now (the
simplest change that closes the gap).

Checked on `dev/check_strategy.py` (development bars, pre-2023,
free/uncounted): `assert_causal` passes, and
`sharpe_annual=0.68, max_drawdown=0.096, trades=11710, fold_win_share=0.75,
exposure=0.999` -- vs. the baseline's development-period
`sharpe_annual=0.014, max_drawdown=0.90, fold_win_share=0.5`. Drawdown and
fold-win-share now clear their thresholds with margin on development
data; `dsr` needs a much higher per-period Sharpe than this to clear its
trial-count-adjusted bar (back-of-envelope: per-period Sharpe needs to
roughly quadruple the current ~0.015 on development data), so later
rounds should look for genuine additional edge (e.g. liquidity-sweep or
FVG/order-block entry timing) rather than further position-sizing
tweaks alone.

Risk: picked `TARGET_VOL` conservatively (drawdown well under the 0.20
cap on development data) for margin against a validation period with
different volatility; it is a scale parameter with no free-floating
upside, so this is a one-way levered-down decision. Turnover is high
(repositions nearly every bar) since size is continuous -- costed
correctly by the backtester, but a future round could consider
discretizing it if that turns out to add robustness on development
data.
