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

## Round 2

Hypothesis: the eval confirmed round 1's own prediction -- drawdown
(0.0955) and trades (4385) now pass, but `dsr` (0.0139) and
`fold_win_share` (0.25) still fail. The scorecard note also pointed out
that trades=4385 is one position change per observation: the
ATR-inverse size recomputes every bar as ATR drifts, so the strategy
pays 10bps/side cost on a resize nearly every bar even on bars where the
trend hasn't changed and the size barely moved -- a pure drag on
risk-adjusted return (`dsr`) with no offsetting signal. The trend read
itself only changes at genuine market-structure shifts (confirmed on
dev: `trend` flips account for a small fraction of the 4385 trades), so
the churn is coming from continuous resizing, not from the ICT signal.

Change: `tools/strategy.py` now rebalances only when the ATR-vol target
differs from the held position by `REBALANCE_BAND = 0.2` (20% of full
exposure) -- a genuine regime shift, not bar-to-bar ATR noise -- or
whenever market structure flips direction (acted on immediately
regardless of band size, so trend changes are never missed). This is a
standard no-trade-band technique for cutting turnover, not a new signal;
tried `sweep_down`/`sweep_up` liquidity-sweep confirmation as an entry
gate on top, as a step toward real signal selectivity, but it cut
exposure and hurt both Sharpe and fold-win-share on development data, so
left out.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`REBALANCE_BAND` over 0.0-1.0 in a scratch script. Trades drop from
11,710 to 529 (a ~95% cut) once the band reaches ~0.1-0.2, and
`sharpe_annual` rises from 0.68 to 1.08 over the same range (plateauing
by 0.2 and unchanged through 1.0, so 0.2 isn't a fragile, knife-edge
pick), `max_drawdown` stays ~0.091 (still well under the 0.20 cap), and
`fold_win_share` is unchanged at 0.75. `assert_causal` still passes.

Risk: the plateau beyond band=0.2 means the strategy is close to "resize
only at trend flips, otherwise hold size fixed" -- if volatility spikes
sharply mid-trend in the validation/holdout period, a 20%-of-exposure
band still lets it derisk, but more slowly than continuous resizing
would. Per the round-1 back-of-envelope, the per-period Sharpe needed to
clear `dsr`'s trial-adjusted bar is roughly annualized ~3 at this
sample size -- turnover reduction alone (this round) narrows the gap
but likely won't close it; the next round should look for genuine
additional edge (entry timing from FVG/order-block/OTE confluence)
rather than further sizing or turnover tweaks.
