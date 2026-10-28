# Pre-registration: holdout rule v2 (what "confirmed" will mean from now on)

Written and committed 2026-10-23, **before any holdout it governs is read**. It applies to every one-shot holdout command written after this date. It does not change, re-label or re-run the seven holdouts already spent.

## Why

The 2026-10-21 review (`docs/research/errata.md`, section 6) found that the old "confirmed" label combined a positive holdout Sharpe, a drawdown no worse than buy and hold's and a **pooled** alpha t of at least 2. Pooling lets the long development sample carry a weak holdout: `sma100+voltarget` was "confirmed" with a holdout CAGR of -6% and a holdout alpha t of 0.56. The label should mean the holdout itself supports the claim.

## The rule

A candidate is **confirmed (v2)** only if all of these hold on the holdout days alone:

1. **Positive Sharpe** after the study's stated costs.
2. **Positive CAGR** after the same costs.
3. **Drawdown** no larger than the study's stated benchmark's over the same days (the benchmark is named in that study's pre-registration).
4. **Bootstrap evidence:** in a 20-day block bootstrap of the holdout returns (2,000 resamples, seed fixed in the pre-registration), at least **80%** of resamples have a Sharpe above zero.
5. **The study's own conditions**, as pre-registered (for example the ensemble check).

A candidate that meets the old conditions but not 2 or 4 is labelled **not rejected (v1)** and is never described as confirmed. The pooled (development plus holdout) alpha t may still be printed as context; it never decides.

## Bookkeeping that goes with it

* The entry in `docs/research/holdout-records.jsonl` is written **before** the report, so a crash cannot leave a read holdout unrecorded; a second read is refused.
* A holdout is spent per **family** (the parent and its clones, found through ledger lineage), not per agent.
* A commit that adds or edits a holdout command must name the pre-registration it follows.

## What it cannot do

A holdout of 21 months can only detect a large effect, so most honest candidates will land at "not rejected". That is the intended result: it says "keep paper trading" instead of "proven". Moving to a stricter label does not make a result more likely to be true; it makes the label match what was measured.

## Status

The rule is adopted as written. The code changes (write-ahead record, family-level refusal, the bootstrap condition in the holdout reports) are separate work and each needs a test that the old behaviour cannot return.

**Implemented 2026-10-27:** `lab/research/holdout_rule.py` (write-ahead `claim`, `finish`, `positive_share`, `label`) with `lab research derivs-holdout` as its first user, and `lab/backtest/holdout.py` refuses a holdout when any agent of the lineage family has run one. The seven earlier research holdout commands keep their own once-only checks and are not re-labelled.
