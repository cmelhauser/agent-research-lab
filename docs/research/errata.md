# Errata: defects found by the 2026-10-21 repository review, and what they change

An independent read-only review of the whole repository (eight reviewers, one per area) found the defects below. Each was checked by experiment before it was fixed. This file says what changed in the **code**, which published **numbers** moved, and what is still **open**. Reports under `docs/research/results/` that are not listed as regenerated were produced by the old code; do not compare their numbers with a regenerated one without reading this page.

## 1. The funded-year simulation paid out after a breach (affects every prop figure)

`lab/research/prop.py` kept simulating the funded year and paying monthly payouts after the account had breached its cap or floor. The income used for the value per attempt was the median over all passers, multiplied by the share that survived, so dead accounts contributed payouts and survivors were counted twice. Payouts now stop at the first breach, the income is the **mean** paid until breach, survival is inside it and no longer multiplied again, and the value per start is taken per cell before the weak quartile.

Two more fixes in the same simulator: the day's close return is now one of the tested points (a loss with no hourly low, such as an ETF part or costs, was never tested against the cap), and each firm's own swap is applied **inside** the challenge and funded paths (it was only a flat adjustment to the funded income, so the evaluation was charged Binance's rate at every firm).

Effect (regenerated: `prop-allocator`, `swarm-long`, `split-account`, `gate-prop`, `attempt`, `prop-layers-study`, `p8-press`):

* Value per attempt at the two eligible firms moved from about break-even to **negative**: HyroTrader $50k -$20 to -$10 (fee $379), Velotrade $50k +$47 to -$240 (fee $419; its pass rate within a year fell from 0.25 to 0.16 once its 18% swap is charged in the challenge).
* The bootstrap in `attempt.md` now has medians of about -$410 to +$60 per attempt, the 5th percentile at the lost fee and the 95th at +$1.3k to +$2.8k: a lottery-shaped payoff with a negative centre.
* `CLAUDE.md` said "about break-even" and "-$250 to +$80"; it has been corrected. The conclusion that the prop route is not a profitable use of money at these terms is **stronger**, not weaker.

Still open: the allocator ranks firms from point estimates on overlapping starts (about seven independent years); the headline now says so and recommends nothing when the best value is negative. The `Paths` of a coin without hourly bars on a day (ETH hourly ends 2026-09-30) still count as zero protection for the last days.

## 2. Point-in-time ties resolved to an arbitrary observation (affects dollar-weak and anything joined to FRED weekly releases)

`pit.asof_join` and `ensemble.known_indicator` sorted rows with a shared availability time using an unstable sort. FRED publishes a week of daily observations at once (`DTWEXBGS`), so on about 19% of days (1044 of 5388 for the dollar index) the join returned an older observation than the newest published one, depending on the sort implementation and array length. It was not a leak, but a stale pick that differed between a truncated and a full store. Ties now resolve to the newest observation. Development Sharpe of `dollar-weak` (2019-06 to 2024-12): 1.436 as coded, 1.600 with the newest observation. The swarm's research-period Sharpe moved from 1.36 to 1.41.

* The one-shot holdouts that used `dollar-weak` (`ensemble-holdout`, `ensemble-three-holdout`, `gate-holdout`, `hypothetical`) were computed with the old tie order and are **not** regenerated (a spent holdout is not rerun). Their verdicts were not tuned on the corrected values.
* The live `dollar-weak` paper account used the same function, so its flag could differ from its backtest; it now follows the corrected flag.

## 3. ETF "total return" lost dividends after the first fetch

Yahoo's `adjclose` is rescaled backwards by every later dividend and the store keeps the first value seen per day, so a series fetched in pieces mixed bases and dropped dividends (T-bill interest, bond coupons) that arrived after the first fetch. The account and the studies now build the total-return level from raw closes and dividends (`yahoo.total_return`), which matches `adjclose` to a few basis points over the whole stored history. The store also no longer keeps the still-open current-day bar. `diversifiers`, `variants` and `strc` read the new series; their reports are not regenerated and differ only at the basis-point level.

## 4. Backtest statistics

* `max_drawdown` ignored a fall on the first bar (the start is now a peak). Reports whose series start with a loss were understated; `classical`, `portfolio`, `gate` and others were not regenerated and differ only where the first scored return is negative.
* A constant non-zero return series had a floating-point Sharpe of about 1e15 (a cash yield could register as a fold win or a PBO winner); noise-level spread now counts as zero.
* `trades` counted any position change, so resizing met a 100-trade gate; only changes of 5% of capital count. Old scorecards keep the old count.
* `assert_causal` used 5 cuts and caught a sparse look-ahead about one time in two; it uses 40. The source audit now refuses `training_bars`, `load_bars`, `importlib`, `os`, `pathlib`, `subprocess` and data files shipped in `tools/`.
* The same tools scored at two commits counted as two configurations in the PBO (a shift of about 0.1 on a gate of 0.2); identical return series now count once.

## 5. The swarm paper account

The published book used the sizer scale of the day just finished, not of the next day (equity at 0.94 of the start published a scale of 1.0 where the floor sizer gives 0.4); a day was frozen with a zero-return placeholder when a member had not yet logged; a guard on the day before a gap was ignored; the guard cost was subtracted under two meanings. All fixed. Paper rows written before the fix keep their old scale; the account has only a few days of history.

## 6. Open findings (design, not fixed here)

* **Holdout verdicts are lenient.** The pre-registered "confirmed" test combines a positive holdout Sharpe, a drawdown no worse than buy and hold's and a **pooled** alpha t of at least 2. `sma100+voltarget` was "confirmed" with a holdout CAGR of -6% and a holdout alpha t of 0.56; `curve-steepening` with a holdout alpha t of -0.01. The label should be read as "not rejected". A stricter, holdout-only rule needs a new pre-registration.
* **Holdout records are written after the report**, per checkout, so a crash or another worktree can read a holdout twice, and `short-trend-holdout` ("never to be run") is not blocked.
* **Eval isolation.** Agent code runs inside the scoring process and can write its own result file; the scoring modules behind the thin trading-agent wrappers are not hash-locked (`evals/HARNESS` is adopted by no agent); reviews are bound to a trial number, not to the eval record; the ledger has no tamper evidence; the one-shot holdout is checked per agent, not per family.
* **Agent coverage.** `lab/` is gated at 100% line and branch. The agents' eval harnesses are not in the gate, and the raw number for them (73% to 93%) understates them: the test helper copies each suite to a temporary folder, so executions are credited to a path under /tmp. A path-mapped measurement by the reviewer put them at about 99% to 100%, with these gaps: `program-repair/evals/programs.py:21` (a dead helper), `program-repair/dev/check_repairs.py:40-41`, `regex-synth/evals/run.py` branches 109->115 and 123->121, `test-writer/dev/check.py:36-61`. Linking the live suites into the helper was tried and **reverted**: a `data-checker` test writes into its suite folder, so with a link it modified the locked `cases.json`. Measuring them honestly needs those tests to stop writing into the folder first.
* **Causal-lag tests.** Several lags in the gate, thread, memory and improvement studies are correct but protected by no test (removing them left the tests green). They need truncation-invariance tests.
* **Suite gaps.** Hidden `report-reader`/`ledger-auditor` cases overlap files that builders can read; the `report-reader-v2` extras (code fences, H3 to H6) are untested; `datetime-extractor` has no hyphenated day-first dates; `program-repair` has no float or bool parameters; `data-checker` and its reference disagree on compact ISO times.
