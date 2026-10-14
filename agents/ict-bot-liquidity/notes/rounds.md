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

## Round 3

Hypothesis: the scorecard tied the two failures together -- `dsr`
(0.0957) needs more Sharpe, not more sizing polish, and `fold_win_share`
(0.25) is stuck because exposure is ~1.0 (always in the market), so the
strategy just tracks whatever the market did in each fold instead of an
edge of its own. It also flagged that round 2's binary sweep-confirmation
gate hurt because it only ever *subtracted* exposure; a gate needs the
rest of the sizing to adapt around it. The untried lever is real
selectivity in entry timing, which the goal names explicitly: ICT's
"optimal trade entry" (OTE) warns against chasing a fresh break of
structure at the worst price of the move.

Change: `tools/strategy.py` now takes the full vol-targeted size on a new
trend only once price has pulled back into that trend's 62-79% OTE
retracement zone (`ote_bull/bear_top/bottom` from `ict_features`) --
otherwise it holds a small placeholder size (`OTE_ENTRY_SCALE = 0.2`) so
a trend that never pulls back isn't missed outright. The placeholder
expires after `OTE_ENTRY_TIMEOUT = 10` bars, after which the full size is
taken regardless (a stale entry-quality signal shouldn't keep de-risking
a trend indefinitely). Unlike round 2's sweep gate, this never zeroes
exposure -- it only delays commitment to the best available price,
exactly the "adapt around the gate" framing from the scorecard. Tried a
continuous premium/discount size multiplier (reward longs in discount,
shorts in premium, scaled by distance from the swing range's midpoint)
first; it hurt sharply even at modest strength (`sharpe_annual` from 1.08
to -1.8 as strength rose from 0 to 1.0 on development data), apparently
because BTC trends spend most of their life in premium/discount
extremes, so it mostly de-risks trends rather than timing entries. Also
tried a continuous liquidity-sweep-confirmation size boost (decaying
multiplier added on top of the base size after a confirming sweep); it
was neutral-to-slightly-positive (`sharpe_annual` 1.08 to 1.10 at
best) but too small to matter next to the OTE change, so left out to
keep this round to one change.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`OTE_ENTRY_SCALE` over 0.0-0.3 and `OTE_ENTRY_TIMEOUT` over 6-15 bars in a
scratch script. The combination is a broad plateau, not a knife-edge --
every `OTE_ENTRY_SCALE` in [0.18, 0.25] crossed with every timeout in
[8, 14] scored `sharpe_annual` 1.0-1.4, versus the round-2 baseline's
1.08 -- and picked `OTE_ENTRY_SCALE = 0.2`, `OTE_ENTRY_TIMEOUT = 10` near
the middle of that region (`sharpe_annual = 1.40`, up from 1.08).
`max_drawdown` fell from 0.091 to 0.019 (still comfortably under the 0.20
cap), `trades` stayed at 539 (vs. 529), and `fold_win_share` stayed 0.75,
so this reads as a general reduction in whipsaw losses from bad-priced
entries rather than a fold-specific fit. Re-checked `TARGET_VOL` and
`REBALANCE_BAND` against their round-1/2 values with the OTE ramp in
place -- both are still locally best at their current settings, so left
unchanged. `assert_causal` still passes (the OTE zone and the
bars-since-flip count both use only the current and past bars).

Risk: `fold_win_share` is still only checked at 0.75 on development data,
same as round 2 -- this round targeted the Sharpe side of the gap more
than the fold-consistency side directly, on the reasoning that fewer
badly-timed entries should generalize into fewer bad folds, but that's
an inference, not something verified directly against fold_win_share
moving on held-out data. If the validation/holdout period has few clean
pullbacks (e.g., it gaps through moves more than development data did),
`OTE_ENTRY_TIMEOUT` will be hit often and this degrades toward round 2's
behavior rather than helping.

## Round 4

Hypothesis: read `lab/backtest/acceptance.py` and `engine.py` before
changing anything, per the scorecard's pointer. `fold_win_share` is a
comparison against a *zero-cost, always-fully-long* benchmark
(`backtest(bars, 1.0, Costs(0,0))`), not an absolute win rate, and
exposure has been ~0.999 (nonzero on almost every bar) for three rounds
straight. That means the strategy has been tracking the benchmark's
full long exposure almost everywhere and only ever beating it where
market structure actually flips to flat/short -- i.e. it wins the one
fold with a real reversal and loses every fold that's a smooth,
sustained trend, because matching exposure while paying cost can only
lose to a free benchmark there. `TARGET_VOL` is an *absolute*
ATR-fraction target, calibrated on development data (2015-2022,
volatile), so in a calmer validation regime it rarely cuts size at all
-- it can't tell "unusually turbulent for right now" from "turbulent in
general," and a swing-confirmed market-structure flip is too slow to
catch a sharp intra-trend correction before most of it has happened.
This is exactly the "optionally gated by volatility regimes" lever in
the goal, which no prior round had implemented.

Change: `tools/strategy.py` adds `_vol_regime_multiplier`: an expanding
(causal, self-calibrating) quantile of ATR-as-fraction-of-price, damping
size to `VOL_REGIME_DAMP = 0.3` whenever vol sits above its own trailing
`VOL_REGIME_QUANTILE = 0.7`, applied as one more multiplier on top of the
existing trend/vol-target/OTE sizing (never a full flatten -- tried that
in the sweep below and it gave back fold-win-share on development data).
This reacts to a relative volatility spike immediately, instead of
waiting for a structure break to confirm the trend has actually changed.

Checked on `dev/check_strategy.py` (development bars, pre-2023): swept
`VOL_REGIME_QUANTILE` in [0.5, 0.9] x `VOL_REGIME_DAMP` in [0.0, 0.5] in a
scratch script (removed after). `sharpe_annual` improves from the round-3
baseline (1.40) across essentially the whole damp in [0.2, 0.5] region
for every quantile in [0.6, 0.8] -- a broad plateau, best at
quantile=0.7/damp=0.3 (`sharpe_annual=1.49`), which is what's picked. A
full flatten (`damp=0.0`) is worse and knocks `fold_win_share` down to
0.5 at several quantiles, confirming the round-3 finding that subtracting
exposure outright (rather than damping it) hurts. `max_drawdown` improves
too (0.019 to 0.015), `trades` is unchanged at 539 (the gate changes
*size*, not *direction*, so it rarely crosses the existing 0.2 rebalance
band on its own), and `fold_win_share` is unchanged at 0.75 (already
passing on dev, so this round can't move it further there -- the real
test is whether it generalizes to the validation regime's different
volatility distribution). Also swept `VOL_REGIME_MIN_PERIODS` in
[100, 500]: sharpe is flat at ~1.49-1.51 throughout, so the window isn't
a fragile pick either. `assert_causal` still passes (expanding quantile
only uses the current and past bars).

Risk: this is a genuinely new lever (not another sizing/turnover polish),
but it's still calibrated entirely on development data, which is a
different volatility regime than 2023-2024; if validation volatility is
more uniformly low, the gate may rarely fire and this degrades toward
round 3's behavior. `fold_win_share` is the metric most at risk of not
moving, since the mechanism here (faster de-risking in a spike) should
help most in folds containing a correction, and least in folds that
trend smoothly with low realized vol throughout -- which, per the
scorecard's own framing, may simply be unbeatable by a cost-paying
strategy against a free full-exposure benchmark.

## Round 5

Hypothesis: the scorecard's own diagnosis -- `fold_win_share` is pinned
at 0.25 for four straight rounds because every lever tried so far
(`TARGET_VOL`, `VOL_REGIME_DAMP`, `OTE_ENTRY_SCALE`) is multiplicative
and applied almost uniformly in time, so it barely perturbs the
strategy's own Sharpe relative to the always-long benchmark's. Decomposed
each dev fold directly (`backtest` with zero cost vs. the benchmark):
even cost-free, the strategy's Sharpe trails the benchmark's badly in the
strongest bull fold (2020-04 to 2021-08, BTC +527%), and mean position
there is tiny and roughly balanced between long and short (+0.0037) --
i.e. market structure built on the detector's default 2-bar swing pivots
flips sign dozens of times during that single trend on minor pullbacks,
so the strategy spends real time wrong-footed (short or flat) inside a
historic rally that a buy-and-hold benchmark rides untouched. That's a
direction/timing problem, exactly what the scorecard pointed at, not a
sizing one.

Change: `tools/strategy.py` now builds the BOS/MSS trend (and everything
downstream that depends on the same swing points -- OTE zone, order
blocks, premium/discount) from `STRUCTURE_PARAMS`, a 5-bar-either-side
swing instead of the detector's 2-bar default, via `lab.features.ict`'s
own `IctParams` (a parameter builders are explicitly meant to tune, not a
new detector). A 2-bar fractal is barely a swing at all, so the trend
read whipsaws on noise; requiring 5 bars of agreement on both sides before
a pivot counts means only pivots that actually held demote the prior
break, cutting false reversals during a strong trend without touching
the BOS/MSS mechanism itself or adding a new signal to misuse. Tried a
second, independent lever first -- a "decisive break" filter requiring
the breaking close to clear the broken level by a tunable ATR multiple
before counting as a flip (screening a feeble poke-through, which ICT
treats as closer to a liquidity grab than a real break, from a genuine
one) -- it helped similarly but the swing-length change alone matched or
beat it at every setting tried, so kept this round to the one, simpler
change. Also tried a stateful "flatten on counter-trend sweep, resume on
reconfirming BOS" gate (a direct stab at "genuinely flat"); it roughly
doubled turnover (539 to 1286 trades) by toggling sign on common,
bar-level sweep/BOS noise and made every metric worse (`sharpe_annual`
1.49 to 0.20, `fold_win_share` 0.75 to 0.5) -- discarded.

Checked on `dev/check_strategy.py` and a scratch probe (removed after):
swept swing length 3-12 (both sides) with the rest of the pipeline
unchanged. Every value from 3 to 10 gives `fold_win_share = 0.75` (vs.
the 2-bar default's 0.75 that only holds up to swing length ~2-3 before
the default's own fold pattern starts moving around -- a much broader
plateau than the single point previously relied on), with
`sharpe_annual` 0.63-1.53 and `max_drawdown` 0.013-0.028 throughout, so
5 (picked near the middle, `sharpe_annual = 1.53`, the best in the
range) isn't a knife-edge choice. Re-checked `TARGET_VOL`,
`REBALANCE_BAND`, `OTE_ENTRY_SCALE/TIMEOUT`, `VOL_REGIME_QUANTILE/DAMP`
against their existing values with the 5-bar structure in place (zeroing
the OTE ramp or the regime damp each independently still hurts
`fold_win_share` back to 0.5), so left all of them unchanged.
`assert_causal` passes -- the new trend read is a pointwise function of
already-causal detector columns (`bos_up/down`, and now swings computed
with the larger window, which `tests/test_features_causality.py` already
covers generally for any `IctParams`).

Risk: the broad plateau is still measured on only 4 dev folds, the same
small sample every round has had to reason from, and the single fold
that fails on dev (the 2020-2021 rally) may or may not resemble any fold
in 2023-2024; a larger swing window is a general de-noising move (same
direction regardless of regime) rather than a fold-specific fit, which
is the best robustness argument available without reading validation
data. If 2023-2024 was itself unusually choppy at the macro-swing scale
this targets, the benefit may be smaller than on development data.

## Round 6

Hypothesis: before touching the strategy, worked out `dsr`'s exact
mechanics from `lab/backtest/acceptance.py` and `metrics.py`, since the
scorecard's "50-80% more Sharpe" framing is an approximation. The trial
variance that sets the deflated-Sharpe bar is `var(history + [this
round's Sharpe])`, so a single much-larger attempt inflates its own
denominator almost 1-for-1 (verified numerically: holding the five prior
rounds' Sharpes fixed and solving for the Sharpe needed this round, the
gap between "achieved" and "required" never closes, even at absurd
Sharpe levels, because the new value dominates its own variance
estimate). The practical implication is that no single round can clear
`dsr` by raw Sharpe alone when the trial history is this short and
low-variance; the right target is the largest *genuine, broadly robust*
per-period Sharpe improvement, same direction as every prior round, not
a number chosen to hit 0.95.

Looked for that improvement in what hasn't been tried: order-block
mitigation as an early exit (no effect -- breaches of the active same-
direction order block are rare, ~20 bars out of 11,724 on dev, and the
0.2 rebalance band absorbs most of that anyway), adding active FVGs as
an alternate OTE-style entry-quality zone (negligible, FVGs and OTE
zones overlap too much to add information), and a liquidity-sweep-
confirmation size boost per round 3's note (made every variant worse on
dev this time, discarded). The lever that worked: the existing BOS/MSS
trend read is purely local (flips on the nearest `STRUCTURE_SWING`-bar
swing), so a correction inside a much larger trend can trip a local MSS
and flip the position against months of higher-timeframe direction --
exactly the 2020-04/2021-08 fold that has lagged the benchmark for two
rounds straight. `tools/strategy.py` adds `_macro_trend_multiplier`: a
long-run EMA of price (`MACRO_TREND_SPAN` bars) gives a higher-timeframe
bias, and whenever the local trend disagrees with it, size is damped to
`MACRO_TREND_DAMP` -- the position-sizing analogue of ICT's top-down
read (check the higher timeframe before trusting a lower-timeframe
break), applied as one more multiplier so it discounts, never overrides,
local structure.

Checked on `dev/check_strategy.py` and a scratch sweep (removed after):
swept `MACRO_TREND_SPAN` over 500-2000 bars x `MACRO_TREND_DAMP` over
0.1-0.4 -- every combination in that whole range improved `sharpe_annual`
over the round-5 baseline (1.53), and every one also lifted
`fold_win_share` from 0.75 to a clean 1.00 (all four dev folds now beat
the always-long benchmark, including the 2020-2021 fold that has failed
since round 3). This is a genuinely broad plateau in both parameters at
once, not a single peak -- picked `MACRO_TREND_SPAN = 1000`,
`MACRO_TREND_DAMP = 0.2` near the middle (`sharpe_annual = 1.615`,
`max_drawdown = 0.0084`, down from 0.0126, `trades = 270`, down from 274
-- comfortably above the 100 floor and barely changed, since this only
scales size, not direction). Caught and fixed a NaN-handling bug during
the sweep (`np.sign(nan) != 0` is `True` in numpy, which would have
misfired the gate during the `MACRO_TREND_SPAN`-bar warmup); re-ran the
sweep after the fix and the plateau held, so the result isn't an
artifact of that bug. `assert_causal` passes (the EMA and the comparison
use only the current and past closes). Re-checked all prior parameters
(`TARGET_VOL`, `REBALANCE_BAND`, `OTE_ENTRY_SCALE/TIMEOUT`,
`VOL_REGIME_QUANTILE/DAMP`, `STRUCTURE_SWING`) with the macro gate in
place; none moved enough to justify changing them.

Risk: `MACRO_TREND_SPAN = 1000` bars is about 5.5 months of 4h data --
long enough to need real history before it engages (NaN, so `1.0`
multiplier, until then), and the dev period's folds are multi-year, so
the gate has limited opportunities to prove itself independently in
each one. The mechanism is symmetric and direction-agnostic (it only
ever discounts disagreement, long or short, never adds a new entry
signal), which is the best robustness argument available without
reading validation data, but a validation/holdout period with faster
regime changes than development's multi-year trends could see this gate
engage less often or more often than intended.

**Round 6 held-out result (do not repeat this approach):** the macro
EMA gate raised dev `fold_win_share` to 1.00 and dev `sharpe_annual` to
1.615, but on the actual scoring data it collapsed `dsr` from 0.4391
(round 5) to 0.0096, `sharpe_annual` from 1.827 to 0.263, and
`fold_win_share` from 0.75 (PASS) to 0.25 (FAIL); `trades` also dropped
from 102 to 97 (FAIL). The broad dev plateau across
`MACRO_TREND_SPAN`/`MACRO_TREND_DAMP` did not protect against this --
the lesson is that a single long-span EMA regime filter, however broad
its plateau looks on development history, is still fit to the specific
shape of the development-era rally (one long, smooth bull run) and does
not generalize to a differently-shaped validation/holdout period. A
"broad plateau on dev" is necessary but not sufficient evidence of
robustness for a *regime-level* overlay the way it was for round 5's
swing-pivot de-noising, which is a property of the detector mechanics
themselves rather than a filter calibrated against one long price path.

## Round 7

Hypothesis: round 6 regressed badly on held-out data (`dsr` 0.4391 ->
0.0096, `fold_win_share` 0.75 PASS -> 0.25 FAIL) despite a broad
development-data plateau, because `_macro_trend_multiplier` is a
slow, regime-level filter calibrated against the shape of one long
development-era rally, not a general improvement to how the ICT
detectors themselves work (unlike round 5's swing-pivot de-noising,
which held up).

Change: removed `_macro_trend_multiplier`, `MACRO_TREND_SPAN`, and
`MACRO_TREND_DAMP` entirely from `tools/strategy.py`, returning
`positions()` to round 5's `trend * scale * ramp * regime` (no macro
term), and trimmed the module docstring paragraph describing the macro
gate. This is a pure revert to round 5's best-measured configuration;
no new lever was added. Looked for a further improvement in the same
spirit as round 5 (detector mechanics rather than a price-history-fit
overlay) but did not find one with a robustness argument independent of
development-period price action, per this round's instructions, so
submitted the revert alone rather than risk a second regression.

Checked on `dev/check_strategy.py`: `assert_causal` passes, and
metrics are back to exactly round 5's recorded values --
`sharpe_annual=1.532, max_drawdown=0.0126, trades=274,
fold_win_share=0.75, exposure=0.997`. Ran `ruff check` and
`pylint --recursive=y` on `agents/ict-crypto-bot`: both clean
(ruff: no findings; pylint: 10.00/10).

Risk: this is a known-good configuration (round 5 scored `dsr=0.4391`,
passing drawdown/trades/fold_win_share, failing only `dsr` itself by a
wide margin that prior rounds' trial-variance analysis suggests needs a
genuinely new, general source of edge rather than another sizing
overlay) -- the risk is only in not finding that edge this round, not in
the revert itself.

## Round 1 fix-up (ict-bot-liquidity): import failure under the scorer's loader

Hypothesis (given, not self-discovered): round 1's committed
`tools/strategy.py` scored nothing because the scorer's loader
(`lab.backtest.acceptance.load_strategy`) never registers the module in
`sys.modules` before `exec_module`, and on Python 3.14
`dataclasses.dataclass` resolves annotations by looking the class's
module up in `sys.modules`, which returns `None` under that loader and
raises `AttributeError` at import time. `dev/check_strategy.py` masked
this because it registered the module in `sys.modules` itself before
`exec_module`, which the scorer does not do.

Change: dropped `from __future__ import annotations` from
`tools/strategy.py` (the root cause -- it made every annotation a string
that needs module-lookup resolution; every annotation in this file is
already a real, already-imported runtime object, so evaluating them
eagerly needs no lookup). No other line changed: `SequenceConfig`,
`_SeqArrays`, `_SeqState` keep their `@dataclass` decorators and field
order, and no strategy logic, parameter, or ablation changed. Also fixed
`dev/check_strategy.py` to load the module the same way the scorer does
(no `sys.modules` registration), so this check can't pass again on
something the scorer can't import.

Checked: (1) imported `tools/strategy.py` with the exact three-line
`importlib` sequence `load_strategy` uses (no `sys.modules` write) --
imports cleanly, `positions` callable, `ablations()` returns all five
keys. (2) `dev/check_strategy.py` (now loading the same way): `causal:
ok`, full-strategy `sharpe_annual=-0.6277566059307053` and all five
ablations' metrics match the pre-fix values exactly (bitwise), so
behavior is unchanged. (3) `ruff check .` and `ruff format --check .`:
clean. (4) `pylint --recursive=y agents`: 10.00/10.

Risk: none expected -- this only changes how annotations are evaluated
at class-definition time, not any runtime value or control flow; the
exact-match Sharpe/ablation check above confirms no behavioral drift.

## Round 2 (ict-bot-liquidity)

Hypothesis: round 1's negative Sharpe, thin trade count, and zero
fold-win-share were symptoms of the same funnel, not three separate
problems. Instrumented a trade-by-trade replay (`dev/_scratch_trades.py`,
removed after use) of round 1's committed config: 199 sweeps led to only
85 confirmed MSS (`MSS_TIMEOUT=30` expired 57% of them) and 56 entries
(`ENTRY_TIMEOUT=20` expired 34%); the 55 closed trades had a 40% win
rate against a near-symmetric ~5% average win/loss -- a losing edge, not
a cost-drag problem -- and shorts (29% win rate) were much worse than
longs (52%). A 2D sweep of `MSS_TIMEOUT` x `ENTRY_TIMEOUT` (fixing the
already-committed `STRUCTURE_SWING=5`) showed development Sharpe is
negative almost everywhere below `MSS_TIMEOUT~50`, and a genuine (not
knife-edge) positive region opens up once the MSS window is wide enough
to let a 4-5 bar swing confirmation actually develop, provided the entry
window stays short (a stale, late retracement is a worse entry, which
matches ICT's own "don't chase" framing). Separately, closing entries on
the bar's *close* landing inside the narrow 62-79% OTE/FVG zone throws
away most genuine intrabar touches on coarse 4h bars -- checking the
bar's traded range against the zone roughly doubled trade count at every
setting tried, with the biggest Sharpe gain next to the already-committed
`STRUCTURE_SWING=4`-5 region. Finally, re-ablating round 1's `risk_sizing`
layer (shrink size as stop distance grows) showed it always scored a
*lower* development Sharpe once removed, over every setting tried -- it
was adding sizing noise, not managing risk well, so per the goal's own
instruction ("a layer that does not help should be removed") it's
removed rather than kept.

Change (`tools/strategy.py`): `STRUCTURE_SWING` 5->4, `MSS_TIMEOUT`
30->120, `ENTRY_TIMEOUT` 20->15 (the middle of the broad, genuine
positive-Sharpe region found by the sweep, not its single best cell).
`_in_entry_zone` now checks the bar's `[low, high]` range against the
FVG/OTE zone instead of just its close (refactored to `_range_overlaps`
+ a 2-zone wrapper to keep argument count under pylint's limit).
Removed the `risk_sizing` `SequenceConfig` field and its ablation
entirely; every entry now takes a fixed `POSITION_SCALE = 0.6` of full
size. Verified a uniform scale leaves the full strategy's Sharpe,
trade count, and fold-win-share completely unchanged (swept
`POSITION_SCALE` 0.2-1.0: identical Sharpe/trades/fold-win-share to many
decimals at every value, since Sharpe is scale-invariant for a uniformly
scaled return stream and the fold-win comparison only depends on sign),
so 0.6 was picked purely to keep `max_drawdown` comfortably under the
0.2 cap (0.146 vs. 0.232 at scale 1.0), not fit to any scored metric.
`ablations()` now has 4 entries (sweep, mss, entry_timing, target); all
four score a lower development Sharpe than the full strategy (previously
`no_mss`, `no_entry_timing`, and `no_target` all scored *higher*).

Checked on `dev/check_strategy.py` (development bars, pre-2023):
`assert_causal` passes (the range check still only reads bar `i`'s own
already-known high/low at its own close). Full strategy:
`sharpe_annual=1.282, max_drawdown=0.146, trades=301, fold_win_share=0.75,
exposure=0.158` -- all four acceptance thresholds would be cleared on
development data (vs. round 1's `sharpe_annual=-0.628, max_drawdown=0.305,
trades=111, fold_win_share=0.0`). Ablations: `no_sweep` (0.341),
`no_mss` (0.294), `no_entry_timing` (0.286), `no_target` (0.685) -- all
below the full strategy's 1.282. Checked trade density by year
(`dev/_scratch_density.py`-style check, removed after use): ~50-60
position changes/year in every full dev year (2018-2022), roughly
double round 1's ~26-38/year, which projects to comfortably over 100
trades on a 2-year validation window if density holds, though this is
an extrapolation from development data, not a guarantee. `ruff check`,
`ruff format --check`, and `pylint --recursive=y agents` (10.00/10) all
pass; note `agents/ict-bot-*` is excluded from pylint's own
`ignore-paths` in `pyproject.toml` (pre-existing, not changed this
round), so the pylint gate here was checked by running it without that
exclusion.

Risk: every number above is measured on development data (2015-2022);
the validation period (2023-2024) is shorter and shaped differently, so
trade density, win rate, and fold composition could all differ. The
biggest single-round change is removing stop-distance-based sizing for
a fixed scale -- it is scale-invariant on Sharpe by construction (a
mechanical property, not a dev-data fit) and should generalize on that
basis, but the `STRUCTURE_SWING`/`MSS_TIMEOUT`/`ENTRY_TIMEOUT` retune and
the range-touch entry check are still calibrated against one dev
sample, same caveat every prior round's parameter choices have carried.
`fold_win_share=0.75` on development data is the first time this metric
has cleared its threshold at all in this agent's history; it rests on
only 4 long dev folds, so it is the number most likely to move on
validation's differently-sized folds.

## Round 3 (ict-bot-liquidity)

Hypothesis: the scorecard's own diagnosis -- round 2 scored
`fold_win_share=0.0` on the validation period despite `0.75` on
development, and `exposure=0.1621`, because the strategy is flat ~84%
of the time, held against a zero-cost always-long benchmark. Over a
fold that rises substantially, a ~16%-exposed strategy has to make
almost all of the benchmark's return from a sixth of the time in the
market, which is not achievable at any realistic per-trade edge.
Reconstructed this directly on development data (`dev/_scratch_trades*`
and `dev/_fold_check*`, removed after use): median hold was 4 bars (16
hours) and mean 12 bars, so most trades close at the first opposing
liquidity pool almost immediately on a 4h chart -- exactly what the
`use_target` design does by construction. Tried widening exits by
trailing the target to each successively nearer-then-farther opposing
pool as nearer ones are swept (reading `nearest_bsl`/`nearest_ssl` live
every bar in `_step_in_position` instead of freezing the level seen at
entry) first; it raised exposure to 0.73 but wrecked risk control on
dev (`sharpe_annual` 1.28 -> -0.30, `max_drawdown` 0.146 -> 0.76, two
ablations scored *higher* than the full strategy) -- a trailing target
with no trailing stop just rides every reversal along with every
continuation, so this was discarded.

Change: `tools/strategy.py` adds a `persist_bias` layer instead. The
sequence still decides and sizes every real trade (full
`POSITION_SCALE` only from a timed entry to its own stop/target,
unchanged), but the direction an entry confirmed is no longer dropped
to flat the moment that trade closes without being stopped out: a new
`established_bias` field (set at entry, reset to 0 only when a stop
invalidates the setup) is held at a reduced `BASELINE_SCALE` through
`_IDLE`/`_WAIT_MSS`/`_WAIT_ENTRY` until either a stop fires or an
opposing sequence reaches its own entry and takes over. This is a
narrower, mechanically bounded version of "let the bias persist" than
the discarded trailing-target attempt -- it never increases the size of
an already-open trade, only keeps a small stake between trades in the
same direction the sequence already confirmed, so it can be and was
ablated honestly (`no_persist_bias` reverts exactly to round 2's
flat-between-trades behavior).

Checked on `dev/check_strategy.py` plus a `BASELINE_SCALE` sweep
(`dev/_scratch_sweep_baseline.py`-style, removed after use): swept
0.05-0.6. Exposure jumps from 0.158 to 0.568 as soon as `persist_bias`
is on at all (the backtester's exposure stat is whether a bar's position
is nonzero, not its size, so this is a step, not a ramp), and stays at
0.568 regardless of scale -- the real lever is `BASELINE_SCALE` itself,
which trades off against Sharpe and drawdown continuously. `full`
Sharpe is highest and `no_persist_bias` loses by the widest margin at
the low end (0.05: 1.328 vs 1.282; 0.1: 1.324 vs 1.282), narrows to a
near-tie at 0.15 (1.285 vs 1.282), and `no_persist_bias` wins outright
from 0.2 up (1.226 and falling vs. 1.282 unchanged) -- so only
`BASELINE_SCALE <~ 0.15` keeps the ablation requirement honestly
satisfied at all, and I picked `0.1`, inside that region with a clear
margin rather than at its edge. `max_drawdown` rises smoothly with scale
(0.147 at 0.1, 0.199 at 0.25, 0.234 at 0.3) -- 0.1 leaves comfortable
room under the 0.2 cap. `trades` rose from 301 to 371 (the new
baseline/stop/handoff transitions are themselves counted), still well
above the 100 floor. Re-checked all four other ablations at
`BASELINE_SCALE=0.1`: all score lower than full. `assert_causal` passes
(`established_bias` is only ever set from the current bar's own entry or
stop condition).

Per-fold decomposition (zero-cost strategy vs. the always-long
benchmark, same 4 dev folds as prior rounds): `persist_bias` flips the
*previously-losing* fold 2 (2016-2018-ish, a moderate rally the 16%-
exposed strategy under-captured) to a win, but fold 3 -- developments's
single biggest rally, +535% cumulative -- stays a loss at every scale
from 0.05 to 0.6 tried, with the strategy-vs-benchmark Sharpe gap never
closing (0.034-0.046 vs 0.046 at best). `fold_win_share` is therefore
unchanged at 0.75 on development data, which I read as expected rather
than as evidence against the change: a single, genuinely parabolic
cost-free benchmark fold may simply be unbeatable by any partial-
exposure, cost-paying strategy, and the goal here (per the scorecard)
was specifically to raise exposure in a way the sequence still
controls, not to force a win on this one dev fold.

Risk: this is calibrated on only 4 long dev folds and the exact
`BASELINE_SCALE` boundary (ablation-honest below ~0.15-0.2) is itself a
dev-data measurement; if 2023-2024 is less persistently trending than
development's multi-year bull runs, the added baseline exposure could
show up mostly as whipsaw cost in choppier stretches rather than
captured upside, since it is unconditional on *size* (always
`BASELINE_SCALE` once established, not scaled to conviction or
volatility). I did not add a volatility- or conviction-based baseline
size this round to keep the change to one lever, as the instructions
asked for a well-reasoned single change rather than a retune bundle; a
future round could revisit the fixed `BASELINE_SCALE` if the eval shows
it over- or under-shoots.

## Round 4 (ict-bot-liquidity)

Hypothesis: the scorecard's correction clarified `fold_win_share` is
Sharpe-vs-Sharpe per fold (4 folds, so `>=0.7` means winning 3 of 4), and
that uniform exposure scaling can't move it (Sharpe is scale-invariant to
a constant multiplier). Measured the fold-by-fold strategy-vs-benchmark
Sharpe on dev directly (never done explicitly before, only the aggregate):
the current config wins folds 0, 1, 3 and loses fold 2 (0.75), driven
almost entirely by much lower volatility than the always-long benchmark in
every fold (e.g. fold 0: strat vol 0.0039 vs bench vol 0.022), not by
competitive mean return. Three real evals in a row scored
`fold_win_share=0.0` on validation regardless of exposure (0.14, 0.16,
0.55) -- round 3's exposure-raising `persist_bias` change moved nothing.

Tried, and rejected on dev evidence, two more exposure/filtering levers
before changing anything: (1) a self-calibrating expanding-quantile
volatility-regime damp, the exact lever that worked for the sibling
`ict-crypto-bot` agent's continuous strategy -- here it only adds
turnover (resizing an already-open discrete position doesn't change
which bars are nonzero, since `exposure` stayed fixed at 0.568 at every
setting) and *lowered* Sharpe at every quantile/damp combination tried,
with no effect on `fold_win_share`; discarded, since the two
architectures are different enough (continuous resizing vs discrete
entry/exit) that the lever doesn't transfer. (2) a minimum
reward:risk filter on entries (skip a timed entry if the opposing
liquidity pool is closer than `min_rr` x the stop distance); every
`min_rr` from 0.5 to 3.0 made Sharpe, drawdown, and `fold_win_share` all
substantially worse on dev; discarded.

While testing (1)/(2), found something more important: swept
`STRUCTURE_SWING` from 3 to 8, re-optimizing `MSS_TIMEOUT` and
`ENTRY_TIMEOUT` jointly at each swing value (a 2D grid, not holding them
at the 4-bar-tuned values). The committed `STRUCTURE_SWING=4` is a
knife-edge, not a plateau, for this sequence architecture: every other
swing value's *best* re-tuned configuration still only reaches
`sharpe_annual` 0.60-0.65 and `fold_win_share<=0.5`, while 4 alone reaches
1.32 and 0.75 -- a sharp, isolated spike across a 7-year dev sample, the
textbook shape of a curve-fit parameter rather than a structural property
of the detector (unlike `ict-crypto-bot`'s swing-length choice, which *is*
a broad plateau for its continuous trend read). This plausibly explains
three straight rounds of `fold_win_share=0.0` on validation despite 0.75
on dev: the "edge" showing up on dev at swing=4 may be development-path
noise, not a generalizable signal. Tried to fix this directly -- a
hard-vote ensemble requiring 2-of-3 nearby swing lengths to agree, and a
soft ensemble averaging independently-run position series at several
swing lengths -- but every combination tried either reproduced a new,
different knife-edge (e.g. swing-set {3,4,6} scored *better* than {4}
alone, which is just more evidence of a noisy, discontinuous response
surface, not a reason to trust that particular set) or regressed toward
a worse mean without demonstrating real robustness. Searching harder over
ensembles is the same overfitting risk in a new shape, so none of this
was adopted.

Change: given no tested fix to the swing fragility was itself trustworthy,
and given every exposure/filtering lever tried this round failed on dev,
made the one change backed by *real scored* evidence rather than a dev
measurement: removed `persist_bias` (added round 3). It scored a higher
development Sharpe than without it (1.324 vs 1.282, a thin margin) and
didn't move development `fold_win_share` either way (0.75 with or
without), but on the two real evals that measured it, adding it made
both `dsr` (0.0186 -> 0.0146) and `max_drawdown` (0.137 -> 0.150) worse.
The goal's own instruction is to remove a layer that doesn't help;
`fold_win_share`/`dsr` are the metrics that matter and both got worse
with it in, so it is removed along with `BASELINE_SCALE`,
`established_bias` state, and its ablation entry. `ablations()` now has
four entries again (sweep, mss, entry_timing, target), matching round 2.

Checked on `dev/check_strategy.py`: `assert_causal` passes, and the full
strategy's metrics are back to exactly round 2's recorded values
(`sharpe_annual=1.282, max_drawdown=0.146, trades=301,
fold_win_share=0.75, exposure=0.158`), confirming this is a clean revert
of just the persist_bias layer. All four ablations score lower than full
(`no_sweep` 0.341, `no_mss` 0.294, `no_entry_timing` 0.286, `no_target`
0.685). Verified the scorer-style import (`spec_from_file_location` /
`module_from_spec` / `exec_module`, no `sys.modules` registration):
imports cleanly, `positions` callable, `ablations()` returns the four
keys. `ruff check .` and `ruff format --check .`: clean.
`pylint --recursive=y agents --disable=missing-function-docstring,
redefined-outer-name`: 10.00/10.

Risk: this round did not find a fix for the `STRUCTURE_SWING` fragility
or for `fold_win_share` itself -- it only stopped making the config more
complex in a direction real evals showed was net-negative. Projected
`dsr`/`fold_win_share` are likely close to round 2's (0.0186, 0.0 on
validation), i.e. this round is unlikely to pass either threshold; the
documented knife-edge finding is meant to focus the next round's
structural work (de-risking the swing-pivot trigger itself, e.g. by
redesigning how a swing is confirmed so the response to nearby parameter
values is smooth) rather than adding another sizing or filtering layer
on top of an already-fragile trigger.
