# Money plan: one firm, lowest fee, smallest account, then step up

> **Superseded 2026-10-23 by `docs/PLAN-swarm-profit.md` (prop economics were corrected to negative at the eligible firms; see `docs/research/errata.md`). Kept for the record.**

Written 2026-10-19 at the owner's instruction. This is the owner's operating plan for making money with prop firms. It is deliberately separate from the research (`docs/PLAN.md`, `docs/PLAN-prop.md`) and the bots (`lab/`): the research and the bots produce a *configuration* (which rules, what size, which layers, with measured pass and survival bounds) and this plan decides *where and how much*. The two sides talk through one interface: the configuration the lab certifies for a given rule shape, and the live evidence from the paper and pilot accounts.

## 1. Fixed rules

* Never more than **$100,000** of account size at any one firm.
* **One firm, one paid attempt at a time.** The next rung only after the current one has paid out.
* Start at the **lowest entry fee and the smallest account** among firms that pass the verification checklist (section 4). Confidence is built with money that is small enough to lose.
* The lab's **pessimistic bound** is the number used for every decision; the optimistic bound is informational.
* Every payout is banked; retained profit never raises the rung beyond what this plan allows.

## 2. The ladder

| rung | account | what must be true to climb here | what must be true to climb on |
|---|---|---|---|
| 0 | none (demo only) | the pause in `docs/PLAN-pilot.md` is lifted: the register's corrections are made and re-run, and the lab reports a pessimistic-bound pass rate and survival the owner accepts | one week on the chosen firm's demo with the same targets, fills measured against the lab's cost and guard assumptions |
| 1 | the smallest size the firm sells (today $5k-$10k at SizeProp, $25k elsewhere; fee $86-$250) | rung 0 done; firm verified in writing (rules, automation, funding, payouts) | funded, first payout received and banked, no breach, live path inside the lab's pessimistic band |
| 2 | $25k (or $50k if rung 1 was $25k) | rung 1 climbed on | two payouts banked; no rule changes by the firm; the lab's live-versus-simulated check still inside the band |
| 3 | $50k | rung 2 climbed on | three payouts banked over at least three months |
| 4 | $100k (the cap) | rung 3 climbed on | this is the top; a second firm is considered only here, with the same ladder from rung 1 |

A failed evaluation, a breached funded account, or a denied payout drops the plan back one rung and triggers a written cause before any new fee.

## 3. Where the money comes from, honestly

At the sizes that are safe against a daily cap, the simulated net income is small: on the order of tens of dollars a month at rung 1 and low hundreds at rung 3, before firm risk. The purpose of rungs 0-2 is not income; it is to prove the process (signals, sizing, guard, execution, payouts) with fees that are small enough to lose. Income, if it comes, is a rung-3 and rung-4 matter.

## 4. Verification checklist before any fee (owner does this; the lab cannot)

1. Written confirmation from the firm of: the rule set (cap, its basis and reset time; floor and its model; time limits; qualifying and consistency rules), the automation policy for the owner's residency, the instruments and their funding or swap, the payout cadence, caps and method.
2. The firm's payout record checked independently (on-chain where offered; complaint clusters; age of the program).
3. A platform-side equity stop confirmed to exist, and its fills measured on the demo.
4. The lab's certified configuration for that firm's rule shape, with both bounds and the time to the target.

## 5. Current state

**Rung 0, not ready.** The adversarial review (register section 9) found the first numbers optimistic; the corrections are in progress. The candidate firms by entry fee, pending verification: SizeProp ($5k at $86, bots policy unknown, 5% floor), BrightFunded ($25k at $197, bots restricted, relaunched 2026-04), FundedNext ($25k at $200, EAs forbidden for US clients), Velotrade ($25k at $225, written API policy, young payout record, 0.8% qualifying days), HyroTrader ($25k at $249, automation allowed by its terms, 5% payout cap, reports of a trailing intraday cap). None is chosen yet.
