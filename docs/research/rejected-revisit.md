# Revisiting what was rejected: three independent audits (2026-10-26)

At the owner's request three read-only reviewers re-read the code behind every rejected or "did not help" result, looking for coding errors, wrong lags and variants that were missed. Each suspicion was checked with a small experiment (scripts were written to /tmp, nothing in the repo was changed, 2025+ data was not read). A wrong lag kills a real edge as easily as it invents a fake one, so this was a search in both directions.

## Bottom line

No rejection was overturned by a coding error. Four things were found that change how a result should be read, and six untried variants worth a pre-registered test. The ICT bots, the derivatives and on-chain signals, short trend, the CFD sleeve and the volatility models stand as rejected; the gate-family and per-coin-cap verdicts are weaker than they looked.

## Findings that change how a result is read

| # | Where | Finding | Effect |
|---|---|---|---|
| 1 | `lab/research/moments.py` (`parkinson`, `har_sigma`) | Two Coinbase bad-tick bars (BTC 2017-04-15, ETH 2017-06-21, a near-zero low) inflate the high-low range: Parkinson variance is 8.7 times the close-to-close variance on BTC (1.17 without the top five bars). HAR's "0.35x volatility" was an artifact (mean exposure 0.25 against 0.68). | The `har-vol` "risk reducer" is not one: with the range clipped at 0.4 its Sharpe is 1.77 against 1.825 and P(better) 0.24. "Nothing replaced the candidate" stands; "one risk reducer" does not. The QLIKE table used the same polluted target. |
| 2 | Deflated Sharpe bar in the gate, memory and variants studies (`portfolio.judge`, `moments.judge_all`) | Trial variance comes from only 3 to 4 columns, so it sits at the 1/T floor, and N is 77 to 85: the hurdle SR0 is 1.22 annualised on the 2021-24 window. The swarm baseline itself has DSR 0.51; `gate-trailing` 0.495 (0.80 at N=10). | The DSR condition cannot discriminate there. `gate-trailing` failed only that condition, then was confirmed on its holdout. Memory fails on drawdown and volatility as well, so it stays rejected. |
| 3 | `lab/research/p6.py` (`cap_aware`, per-coin caps, item 2) | K = 0.8 of each coin's own worst day lets two correlated coins breach the account cap together; weak-quartile survival is 0.0. At K = 0.3 survival is 0.65 with pass 0.20 against 0.21 baseline, which meets the adoption rule. Items 3 and 4 were judged against item 2. | "No item adopted" is design-fragile. Re-test with cap divided by the number of coins, pre-registered. (The pre-registration file had been deleted from the tree; it is restored from commit 85b1e77.) |
| 4 | `lab/backtest/acceptance.py:150` | Any position change still counts as a trade, so the "at least 100 trades" gate is lenient; the 5% fix from the errata reached only `engine.py`. `BASE_TRIALS = 162` also counts 135 correlated timeframe-scan tests as independent trials. | Does not explain the ICT failures (the Deflated Sharpe fails mostly on the trial count: PSR at one trial is 0.995, DSR 0.45 at 170). Changing it needs the eval harness re-locked. |

Smaller items: the altcoin `breadth` flag is one day staler than the trend signal (an off-by-one; fixing it lifts its Sharpe from 0.98 to 1.04, still below the candidate's 1.13); `four-coin` and `xrp-sol-trend` fail the Deflated Sharpe bar only because of the lab-wide trial count (four-coin Sharpe 1.40 against 1.13, P(better) 0.82), so they were "not tested fairly" rather than "tested and failed"; the timeframe scan charges a round trip on every event of a state signal (held-position backtests on both signs still find nothing beating buy and hold at 10 bps a side); derivatives data covers only 1.7 to 3 years, so the studies could detect a correlation of 0.04 to 0.12 at best, and the two leads were ranked by raw size, not p-value.

## Verified clean

* **ICT detectors:** a brute-force re-implementation on 30,000 real 1h bars matched all 4,312 swing highs; the bearish logic mirrors the bullish logic exactly. **Engine, PSR, DSR, PBO, overfit:** correct against `quant-validation.md`; fills and costs match a hand-built test.
* **Derivatives and on-chain:** timing correct (shifting signals by -1, 0, +1, +2 bars shows no leak and no hidden edge); signs right.
* **Short trend:** funding sign and charging correct; worse than long in every year except 2022.
* **Lags in the gate, memory, thread-parity studies:** perturbing returns after a day left earlier weights identical, so the lags are right; only the missing truncation tests remain (errata section 6).
* **Time-series models, ensembles, analog, long history, the no-trade band:** stand. **CFD sleeve:** the null stands; 365 against 252-day annualisation is immaterial (Sharpe 0.328 against 0.318) because the exposure cap binds; the flat 5% swap overcharges zero-rate years and the SPY series omits dividends.

## Untried variants worth a pre-registered test (priority order)

1. **Four-coin basket and `xrp-sol-trend` under a trial count of their own family** (forward paper account is the only clean test; 2025+ is spent for them).
2. **Derivatives and on-chain features as filters on the trend rules** (as `dollar-weak` works), on BTC and ETH, at daily and weekly horizons, with extreme-event triggers (|funding z| above 2) and a long-window MVRV percentile.
3. **HAR volatility with the range clipped** and vol-normalised gate and memory scores.
4. **Per-coin caps at cap divided by the number of coins** (P6 item 2 again).
5. **Higher-timeframe ICT (4h/1d) as a filter on the trend rules**, killzone-conditioned entries, swing width above 5, ICT on ETH.
6. **A CFD sleeve levered to the swarm's volatility** with a swap linked to the policy rate.

## Fixes to make, each with a test, before any re-run

* Clip or winsorise the range in `parkinson` (and add a test with a bad-tick bar).
* Truncation-invariance tests for the gate, memory and thread-parity lags; a test that removing the `breadth` lag changes its result.
* Use the 5% material-trade rule in `acceptance.py` and re-lock the evals that depend on it; compute the Deflated Sharpe with effective trials and report N.
* State, in every future pre-registration, how the trial count is chosen (effective trials from the measured correlation, or the family's own).

## Status, 2026-10-31

Variants 1 to 4 above have been re-tested under their own pre-registrations and none was adopted. Variants 5 and 6 have not been run. The only fix still open is a truncation test for the gate and thread-parity lags (`NEXT_STEPS.md`).
