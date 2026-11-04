# The big picture: a profitable swarm, a prop pass, and the steps to get there

Written 2026-10-23 at the owner's request ("step back, summarise all work and statistics, and plan detailed iterative steps for passing prop trading and making substantial profit"). It supersedes nothing: `docs/PLAN-pilot-own-capital.md` (the pilot), `docs/PLAN-prop.md` (the prop track, paused), `docs/PLAN-improvements.md` (process) and `docs/research/errata.md` (what the review corrected) remain the detail. Numbers below come from `docs/research/results/` and are quoted with their caveats.

## 1. Where we are

### 1.1 What has been built

| area | state |
|---|---|
| Training lab | 18 agent packages; 9 promoted (the non-trading ones: `report-reader`, `rules-guard-v2`, and so on), 6 ICT trading agents that never passed their bars, 3 candidates. Hidden hash-locked evals, ledger, red-team review, owner-only promotion. |
| Research | 95 counted trials, 36 pre-registrations, 62 generated reports, 7 one-shot holdouts spent (`docs/research/holdout-records.jsonl`). Every search is counted; "best" is only drawn from tests that survive correction. |
| Data | Point-in-time store (`event_time`, `available_at`), Coinbase, Binance archive, FRED first releases, Yahoo, DefiLlama, CoinMetrics, hourly recorders for data that cannot be back-filled. |
| Strategies | Long/flat trend rules on BTC, ETH, SOL; `dollar-weak` filter; ETF sleeves (`defensive-trend`, `faber-4`, `managed-futures`); a swarm that gives equal votes to the members; `gate-trailing` as a risk-reducing alternative. |
| Paper trading | Six simulated accounts (incumbent, shadow, dollar-weak, ETF, `sol-trend`, swarm) running hourly since 2026-10-18 to 2026-10-20; **4 to 9 days of history, which is noise**. |
| Pilot tooling | Order sheet and fill log, stop rules, a deterministic executor with a kill switch, a Binance.US adapter (read-only until told otherwise), a SOL satellite capped at 10% of equity, a read-only Alpaca **paper** adapter, an AWS deployment draft. **No key is deployed and no real order has been sent.** |
| Quality bar | 1,127 tests at 100% line and branch coverage of `lab/`, pylint 10/10, ruff clean; mutation testing of the money path (357 surviving mutants cut to 46 reviewed equivalents; it found a real stop-threshold bug). An 8-area independent review found and fixed the prop-simulator payout bug, a point-in-time tie bug and others (`docs/research/errata.md`). |

### 1.2 The statistics that matter

Backtests are not live results. Costs are 10 bps per side unless stated.

| question | result |
|---|---|
| Four paper accounts held 25% each, 2019-06 to 2024 | Sharpe 1.52, max drawdown 21%, CAGR 33% |
| The same, 2025-01 to 2026-10-22 (the holdout, partly spent; regenerated 2026-10-23 with the corrected point-in-time tie handling) | Sharpe 0.85, drawdown 17%, CAGR 14%; BTC buy and hold: Sharpe 0.04, CAGR -7% |
| Crypto accounts alone in the holdout | incumbent Sharpe 0.32 (CAGR 5%), shadow 0.53 (9%), `dollar-weak` 0.76 (21%) |
| Swarm vs `gate-trailing`, 2025-01 to 2026-09 | swarm Sharpe 0.88, drawdown 18.6%; gate 1.24 and 5.6% (it did not hold up on a long ETF history) |
| Cost sensitivity, full history | 10 bps/side: Sharpe 1.38; 60 bps: 1.11 (CAGR 22%); 100 bps: 0.89 |
| Prop challenge, weak quartile of the 32 no-clock static-floor rule shapes | pass within a year about 17% to 30% for the crypto swarm, depending on window and size |
| Value per $50k attempt at the eligible firms (bots allowed, rules verified) | HyroTrader about -$10, Velotrade about -$240; positive only at firms that restrict bots or are unverified |
| Attempt study (a different strategy in the challenge and funded year, timed starts) | medians -$410 to +$60 per attempt; a lottery-shaped payoff with a negative centre |
| Altcoins | `sol-trend` confirmed alone, failed the ensemble check; XRP never earned a place; extra coins add beta (pairwise correlation 0.52 to 0.79) |
| ETF sleeves as diversifiers | correlation about 0.13 to 0.15 with the crypto accounts; best holdout results, but chosen partly after seeing 2025-26 |
| CFD-proxy sleeve for the prop lane (trial 95) | **failed**: Sharpe 0.33 with no swap, 0.05 at 1.4 bps a night, -0.67 at 5 bps; the overnight swap kills a held ballast |
| Idle-cash yield | worth about 4 points a year if cash can earn interest |

### 1.3 What this says, plainly

1. There is a real but modest edge: trend rules cut crypto's drawdowns and have beaten buy and hold, mostly by being out of the market. The best honest forward expectation is a Sharpe of 0.6 to 1.0 after costs and a CAGR in the low teens to twenties of a percent, with 15% to 30% drawdowns. It is not guaranteed and 2025-26 was one regime.
2. The research-period figures were produced on data the strategies were chosen on; the holdout is the fair number, and it is lower.
3. At $250 the pilot earns tens of dollars a year. Its value is proving execution (fills, fees, tracking), not profit.
4. Prop trading, as the simulator now prices it, is a lottery ticket with a negative centre at the firms we may use. The levers that could change that are the pass rate (the target needs absolute return, the floors and daily caps cap the risk you can take) and the fee. Nothing found so far moves the pass rate by more than a few points.
5. "Substantial profit" therefore needs either more capital in the own-capital lane, run for years, or a prop firm whose terms make the arithmetic positive. Both are gated on evidence we do not yet have.

## 2. The plan

Three lanes run side by side, each with its own gates. A step is done only when its acceptance test passes; if it fails, the lane stops and the owner decides.

* **Lane A, own capital** (Binance.US crypto now; Alpaca ETF sleeves later): prove execution and tracking, then scale slowly.
* **Lane B, prop**: keep the swarm prop-compatible, find a firm where the arithmetic works, and pass a challenge only when it does.
* **Lane C, research and process**: improve the strategy and the machinery that judges it, never by looking at the spent holdouts.

### 2.1 Lane A: own capital

| step | what | acceptance | when |
|---|---|---|---|
| A0 | Merge the open PRs; owner funds Binance.US ($250 USDC), records the deposit (`lab paper fill --deposit 250`), puts the key in AWS Secrets Manager | `lab paper ping` shows the USDC; `lab paper sync` says balances match | now to 2026-12-14 |
| A1 | Run the executor as a **dry run** on AWS every day for four weeks | no `stopped` run without a recorded cause; dry orders match the order sheet; kill-switch drill (flag, env, file) rehearsed | to 2026-12-14 |
| A2 | Stage 0 shakedown with the pilot's gate G0: live, tiny size, one product at a time | every fill reconciles; realised cost per fill within 2x the model; no unexplained state | from 2026-12-14 |
| A3 | Stage 1 (G2 on 2027-01-29, 12 weeks at the pilot amount): swarm vs `gate-trailing` decided on forward data | tracking gap under 2 points; costs within the model; drawdown inside the 20% stop | 2027-01-29 to 2027-04-23 |
| A4 | Add the idle-cash yield only if the terms keep the cash instantly sellable; measure the shortfall report (rolling gap to paper split into fees, spread, delay and misses) | shortfall under 1 point per quarter | 2027-Q2 |
| A5 | Alpaca paper account for the ETF sleeves (own account number kept out of the repo): paper-trade the sleeves for 8 weeks, compare with the `diversifier-etf` backtest | tracking gap under 2 points, quote spreads measured during market hours | 2026-11 to 2027-01 |
| A6 | Scale rule: capital at most doubles once every 12 months, only after the yearly return review | tracking and costs held, drawdown inside the band | from 2027-10 |

### 2.2 Lane B: prop

The arithmetic first. At a $50k account with 80% split, value per attempt is roughly `P(pass) x funded income x $50k x 0.8 - fee`. At HyroTrader's income (3.75% of the balance a year) and $379 fee, break-even needs P(pass within a year) of about 25% and each extra 10 points of pass rate adds about $150. Velotrade's 18% swap cuts income to 2.8% and its pass rate to 16%. A prop attempt makes sense only when the weak-quartile pass rate is about 35% or higher at a firm whose bot rules and US eligibility are confirmed in writing.

| step | what | acceptance | when |
|---|---|---|---|
| B0 | Send the firm questions (`docs/research/firm-questions.md`) to the shortlist and keep the written answers in the repo | bot rules, US eligibility, refund terms, swap, payout conditions answered in writing for at least two firms | 2026-11 |
| B1 | Re-run the allocator with the written terms; pick no firm unless value per attempt is positive with a bootstrap 5th percentile no worse than the fee | a firm with positive value and a P(pass) of at least 35% in the weak quartile | after B0 |
| B2 | Lift the pass rate legitimately: test, under a pre-registration, sizing that keeps equity above the floor and stops adding risk near the 5% cap (the P8 press failed; the floor-aware sizer is already on) and the per-firm best size | weak-quartile pass up by at least 5 points on pre-2025 data, then confirmed on forward paper data | 2026-12 to 2027-03 |
| B3 | Paper-trade the exact prop book (BTC, ETH, SOL where the firm lists it) with the firm's real instrument list, costs and swaps | 12 weeks, distance to the floor never under 40% of the buffer, no daily cap breach | from the first confirmed firm |
| B4 | One paid attempt at the smallest eligible size; one at a time; fee is the whole risk | pass or stop; the result goes into the ledger either way | only if B1 to B3 pass |

Prop transfers only crypto. The CFD-proxy sleeve failed, so no index or commodity sleeve is in the prop book; the ETF sleeves stay in the own-capital lane.

### 2.3 Lane C: research and process (in priority order, all pre-registered, none read from the spent holdouts)

| step | what | why it matters |
|---|---|---|
| C1 | Extend mutation testing to `lab/backtest/metrics.py` and `lab/research/prop.py` | the prop simulator is the number behind every prop decision, and it already had one payout bug |
| C2 | Property-based tests for the laws we know (causality, drawdown unchanged by deposits, value never below minus the fee, payouts stop at a breach, executor idempotence) | coverage does not check answers; properties do |
| C3 | Holdout rule v2 (judge on holdout evidence only) and a Romano-Wolf step over the 25-agent pool | the old "confirmed" label let a rule with a -6% holdout CAGR pass |
| C4 | Forward evidence: monthly `gate-forward` and `complement-forward` runs; no decision before 120 forward days; a sequential test instead of a fixed wait | the only unspent test of the swarm and the gate |
| C5 | Execution-shortfall report as the live metric | separates bad research from bad implementation |
| C6 | New return sources, one at a time: idle-cash yield, a stricter cost model with real fills, then uncorrelated sleeves on prop-tradable instruments other than index and commodity CFDs (for example other crypto-native carry or basis, only where a US venue allows it) | stop adding more correlated crypto agents |
| C7 | Operational drills each month: kill switch, exchange outage, stale decision, torn log | the first time they run must not be a real one |

### 2.4 Status, 2026-10-23

| step | state |
|---|---|
| A5 Alpaca paper | adapter, `ping-alpaca`, `etf-orders` built and merged or in review (#86, #90, #91); keys verified against the named paper account with $250; first paper orders wait for market hours |
| A4 shortfall report | built (`lab paper shortfall`, #93); idle-cash yield researched: nothing verified on Binance.US, about $5 a year at $250 (#95) |
| B0 firm terms | HyroTrader's own pages answer US eligibility (allowed), bots (allowed on your own strategy) and the refundable deposit (#92); refund conditions, reset hour, payout cap and the hourly-flatten question still need the firm in writing |
| C1 mutation testing | money path done (#83); `metrics.py` done (#94); `prop.py` run in progress |
| C2 property tests | first seven laws (#96) |
| C3 holdout rule v2, Romano-Wolf | rule pre-registered; Romano-Wolf over the pool: 0 of 25 agents beat the equal mix (#97) |
| C4 forward evidence | `gate-forward` reports 0 forward days (the Binance archive for October is published in early November); nothing to decide before 120 days |
| C6 new return sources | designed, nothing run (#98); the CFD-proxy sleeve already failed (#88) |

## 3. Kill criteria and risks

* Stop and review if: the pilot's drawdown reaches 20%; tracking gap above 2 points for 28 days; a reconciliation mismatch that cannot be explained; a stop rule trips and the executor does not flatten; any key exposure.
* Do not read the spent 2025+ data to tune anything. Forward paper data and fresh pre-registrations are the only evidence.
* A good quarter does not raise the size and a bad quarter does not trigger a top-up.
* The strategy can lose money in a regime unlike 2025-26 (trend rules bleed in chop). Plan for a flat or negative year.

## 4. Decisions needed from the owner

*As of 2026-10-23. Items 1 and 5 are done and the current list is in `NEXT_STEPS.md`.*

1. Merge #84, #87 (superseded by #88), #88 and the other open PRs when CI is green.
2. Fund Binance.US with $250 USDC, record the deposit, and place the key in Secrets Manager (A0). The lab never holds a key.
3. Reset or leave the Alpaca paper balance (it still showed $100,000 on 2026-10-22); the paper account number stays out of the repo.
4. Approve sending the firm questions (B0) and say which firms to include.
5. Approve starting C1 (mutation testing of the statistics and the prop simulator).
