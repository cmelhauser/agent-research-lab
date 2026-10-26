# The pilot as an experiment (a proposal for the owner; the pilot stays paused)

> **Superseded by `docs/PLAN-swarm-profit.md` (lane B). Kept for the record.**

Written 2026-10-20. `docs/PLAN-pilot.md` is **still paused** and nothing here lifts the pause. This is the case for treating one small paid attempt as *the purchase of information*, and the conditions under which it would be worth buying.

## Why information, not profit

The corrected allocator (after the 2026-10-21 errata: payouts stop at a breach, each firm's swap is charged in the challenge) puts one attempt below break-even (Velotrade -$240, HyroTrader -$10 per $50k attempt), the attempt-level study found no policy that improves it (`docs/research/results/attempt.md`), and the bootstrap spread runs from losing the fee to about +$2,000. The simulator cannot answer the questions that decide the sign:

| unknown | what the simulator assumes | what a paid attempt measures | effect on value per attempt |
|---|---|---|---|
| Funding or swap charged | the Binance rate, 8.6% a year of held notional | the actual charge on the statement | about +$300 per attempt if none is charged |
| Payout reliability | paid in full as the terms say | whether a first payout is paid, how fast and in full | the whole income term |
| Funded life | survival 75-80% a year, income for up to four years | how long the account lives and what the firm does at the floor | +$1.5k to +$1.9k if four years |
| Fills and fees | 30 bps per side | the realised fill prices against the strategy's decision prices | the pass rate |
| Rule enforcement | cap and floor on hourly lows | the firm's own breach calculation, day reset and cap basis | pass and survival |
| Automation tolerance | allowed in writing | whether the firm acts on the orders as sent | eligibility |

One attempt's *outcome* is a single draw and says little; its *measurements* are what the plan buys.

## Conditions before spending a fee (all of them)

1. The written answers in `docs/research/firm-questions.md` are in, in writing from the firm, and the firm is eligible for a US resident with the planned automation.
2. A week on a demo that uses the same platform and schedule, comparing fills and funding with the assumptions.
3. The fee is refundable or the cheapest available: HyroTrader $25k, $249, deposit refunded with the first payout (if confirmed); FundedNext is excluded for US automation.
4. One attempt, one firm, at $25k, with the strategy and sizing already in `docs/PLAN-pilot.md` (the unchanged crypto trio or the gate, unlevered, with the sizer and the daily guard) and a kill switch tested on the demo.
5. The owner's written approval of the fee and the plan.

## What to record, and what each result changes

* Every order, fill and fee against the strategy's decision price (slippage), daily.
* The funding or swap charged each day, against the model.
* The firm's cap and floor figures each day, against the simulator's.
* The first payout: date requested, date received, amount against the terms.
* After the run, update `lab/research/allocator.py` inputs (funding, costs, payout cap) and the assumptions register with measured values, and rerun the allocator.

## Stop rules and what is not changed

Stop on the pilot plan's rules (guard, stale data, drift, firm rule change, payout delay). Do not scale, add firms or raise the size because the attempt passed: a pass or a fail is one draw. The decision to run a second attempt follows from the measurements, not the outcome.

## Cost cap

One fee, about $250, plus any reset the owner chooses. If the answers show the firm is ineligible or charges a swap that makes the value clearly negative, the spend is not made and the questions were the product.
