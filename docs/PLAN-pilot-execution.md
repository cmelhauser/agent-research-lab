# Pilot execution and the improvement loop: API orders from the owner's cloud, linked to the lab

Written 2026-10-21 at the owner's request, after these instructions: fund the pilot with **$250 in USDC**; trade through an API on the owner's cloud account, as cheaply as Coinbase allows; maximise profit **while staying inside prop-firm rules, so that the same swarm can later run on prop accounts**; keep developing, testing and learning new ideas while it trades, with the cloud swarm linked to this repository and fed back by it.

This is a design for the owner to approve or change. **Nothing here is built or switched on.** It changes one standing rule (`CLAUDE.md`: "no orders, no keys"), which stays in force for the paper accounts and for every session of the assistant: only the owner's own deployed code may ever place an order, and the assistant never holds a key. It is not financial advice.

## 0. Owner's answers, 2026-10-21

* Cloud: **Claude cloud compute**, the owner's own. Phase 1 (read-only) and the learning/reporting agent fit it. The live executor needs one more decision (section 6).
* Venue: **find the best account for this trading; it need not be Coinbase.** Research is in `docs/research/venue-comparison.md`: on published fees Binance.US (0% maker, 0.02% taker) is far cheaper than Alpaca, Gemini, Kraken or the Coinbase entry tier; it carries state-availability and counterparty questions the owner must check. Coinbase Prime is institutional and not an option.
* Approved: phase 1 (read-only key), building the executor with the lab's review, and the limits of 25% of equity per order and 50% per day (buys only; sells are never limited).
* Built so far (venue-agnostic, no keys, nothing placed): `lab/execution/` (broker interface, dry-run wrapper, the daily executor) and the pilot tools. The venue adapter is the next piece, once the owner picks a venue.

## 1. What the assistant will and will not do

* The assistant (this CLI, any cloud session) **does not place trades and never receives exchange keys.** Executing trades and entering credentials are outside what it may do, with or without the owner's say-so.
* It **can write, test and review** the executor as ordinary code, and run it against a fake exchange. The owner creates the exchange key, stores it in the cloud's secret manager, and deploys the job. The key is read by the job at run time, never printed, committed or sent to a chat.
* The executor is **deterministic code with hard limits, not an AI agent making calls.** An LLM deciding live orders would add failure modes (prompt injection from a web page, a misread number) for no edge. The assistant's cloud role is analysis, reporting and proposing changes (section 6).

## 2. Which Coinbase product, and what it costs

| option | verdict |
|---|---|
| **Coinbase Prime** | Institutional: reported minimum around $500,000, custom pricing, entity KYC. Not available to a $250 account. Ruled out. |
| **Coinbase Advanced Trade** (REST API, CDP keys) | The cheapest product open to a $250 account on Coinbase. Volume-tiered fees: at $250 the account sits in the **entry tier**; secondary sources put it near 0.6% maker and 1.2% taker (unverified: Coinbase's own schedule returned an error to the assistant, and Coinbase says it lowered spot fees). **The owner reads the exact tier in the account (Fees page) and tells the plan.** |
| other US venues (Kraken Pro, Gemini, Binance.US) | Possibly cheaper at entry. Unverified here; the lab already allows Binance.US spot only for data. A venue switch is a separate decision with its own key and its own checks. |

**Why fees decide this.** The backtests charge 10 to 30 bps per side. The incumbent rule turns over about 13 times its equity a year, so a fee of 30 bps per side costs about 3.9% a year and 60 bps about 7.8%, against a hoped-for return near 10% to 15%. At the entry tier the pilot could pay most of its edge in fees. Levers, in order:

1. **Maker (limit) orders** instead of market orders: post-only limits near the touch, a timeout, and a market fallback only when the target is flat or the stop rules say so.
2. **A wider band and fewer rebalances**: trade only when the book moves by more than about 2% of equity (already in the order sheet); consider a daily, not hourly, cadence.
3. **USDC pairs** (BTC-USDC, ETH-USDC): the owner starts in USDC, so no USD conversion is needed. Whether Coinbase prices the USDC pairs lower must be read from its fee page; do not assume.
4. **Tier by balance or volume:** Coinbase tiers can use total balance as well as volume; the owner checks whether $250 ever qualifies for more than the entry tier.

The G1 gate in `docs/PLAN-pilot-own-capital.md` (realised cost at most 30 bps per side, within 2 points of paper) stays; if the entry tier cannot meet it, the shakedown says so cheaply, with the plan's smallest amount.

**Within Coinbase's limits.** A CDP key needs the `trade` scope to create orders and `view` to read balances and fills; `transfer` (moving funds between portfolios) is a separate scope the executor never gets, so a leaked key cannot withdraw. The key must be ECDSA (Ed25519 is rejected by the brokerage API). Orders carry a `client_order_id`, so a retry cannot double-fill. Rate limits and minimum order sizes are read from Coinbase's current documentation when the executor is built; the $250 account makes small orders (an ETH leg of about $20 to $25) so the minimum order size has to be checked per product.

## 3. The executor (proposed `lab/execution/`, deployed by the owner)

* **Schedule:** once a day after the swarm's decision (about 00:30 UTC) for the book, plus an hourly check for the intraday guard (the same 3% loss as the paper swarm's).
* **Inputs it trusts:** the swarm's latest decision, read from a file the cloud job pulls from this repository at a pinned release tag, and the exchange's own balances. It never trusts a chat message or a web page.
* **Steps:** read balances and open orders (view) → build the order sheet (existing `lab paper orders` logic) → run every order through `rules-guard-v2` with the pilot's rules → place only orders that pass → record each fill from the exchange into `paper/pilot/fills.jsonl` (this replaces the manual fill log) → reconcile cash and coins with the exchange; any mismatch stops trading.
* **Hard limits in code, not in config the job can change:** only BTC-USDC and ETH-USDC; spot only; gross at most 1x equity; at most one order per product per run; a maximum single order and a maximum daily notional as fractions of equity; no withdrawals or transfers; a kill switch (a flag in the secret store or a file the owner can set) that makes the job flatten and stop; any exception ends the run without a retry loop.
* **A dedicated Coinbase portfolio** holding only the pilot's funds, so the key's blast radius is that balance (the owner confirms the key can be scoped to a portfolio; the assistant has not verified this).
* **Phases, each needing the owner's written go-ahead:**
  1. *Read-only key:* balances and fills flow into the lab; the manual fill log is automatic. No orders.
  2. *Dry run:* the executor builds and guard-checks orders and writes them to a log; the owner compares them with the order sheet for two weeks.
  3. *Live at $250* with the limits above. Scale only on the calendar in the pilot plan.
* **Review before phase 3:** the executor gets the lab's usual tests (fake exchange, 100% coverage, the failure cases: timeouts, partial fills, rejected orders, duplicate runs, stale decision, mismatched balances) and a red-team review, and the owner deploys it themselves.

## 4. Prop-compatible by construction

Maximising profit while staying inside prop rules means the pilot is not allowed a book that a prop account would refuse:

* The live book is the swarm **with the floor-aware sizer on** (now the pilot default) and the intraday guard at 3% of equity (60% of a 5% daily cap), the same layers the prop simulator adopted.
* `lab paper challenge` is extended to the pilot's own equity, so each week the pilot's real path is run through the 32 no-clock, static-floor rule shapes. A failed cell is a finding, not an alert to override.
* Firm-specific rules the simulator does not model (news windows, consistency rules, maximum leverage, instrument lists) are collected in `docs/research/firm-questions.md`; before a swarm goes to a prop account the order guard's rule set is extended for that firm and re-tested the same way `rules-guard-v2` was.
* Prop account sizes stay under the owner's $100k per-firm cap, one attempt at a time (`docs/MONEY-PLAN.md`); the prop route's expected value per attempt is negative at the eligible firms after the errata (about -$10 to -$240 per $50k attempt, `docs/research/errata.md`), so it stays a later option.

## 5. The improvement loop: how the cloud swarm learns without fooling itself

Learning from a $250 account's profit and loss is mostly noise: three months cannot separate a Sharpe of 0.5 from zero. The loop therefore feeds back **process and out-of-sample evidence**, not recent returns.

**Feedback in (daily to monthly, automatic, read-only):**
* realised cost per fill and tracking against the model (pilot report, alerts);
* forward returns of every pool agent and every candidate since the registration date (`gate-forward`, `complement-forward`, and a new forward table for each new idea);
* the recorders' history (order-book depth, options, liquidations) as new raw material;
* the pilot's weekly mock-evaluation result under the prop rule family.

**Ideas out (always through the lab's gates):**
1. An idea is written down first as a pre-registered plan (`docs/research/preregistration-*.md`), counted in the trial total.
2. It is tested on development and validation data only. The 2025+ holdout is spent for the current pool; a new idea's honest test is **forward data from its registration date**, judged on a criterion fixed in advance, with no decision before 120 forward days.
3. Trained agents go through `/train-agent` against locked evals, a red-team review and the structural bar, as the complement agent did.
4. A passing idea becomes a paper-only candidate next to the swarm. It does not trade.

**Change into the live swarm (the only door):**
* The live member list and weights are a versioned file (`MEMBERS` pinned, as today). A change needs: the forward criterion met, a red-team pass, the owner's written approval recorded in a pull request, and two weeks of shadow running in paper. Changes happen on a monthly calendar, not after a good or bad week.
* **No tuning on the pilot's own P&L, ever.** The executor, the book and the stop rules are frozen between reviews.

**What the cloud agent may do:** run the monthly forward reports, read the pilot's logs (read-only), open pull requests with results and proposed changes, and flag anomalies. It **may not** change the live configuration, hold a trade key, or approve its own changes. This is the existing `gate-forward-monthly` task, extended to the pilot.

## 6. Cloud: what the owner needs to decide

**Update.** The owner chose Claude cloud compute. As far as the assistant knows, the only thing that runs there is an agent session. That is right for the **learning and reporting agent** and for **phase 1** (a read-only key reading balances and fills). It is **not** a place for the live executor: a session that runs the executor would be an AI placing trades with a trade key in its environment, which the assistant will not do and which adds an injection risk (anything the session reads could try to move the key's authority). The executor must be the same deterministic job on a scheduler that has no model in the loop (a scheduled GitHub Actions workflow with an environment secret, or a small cloud function). The owner decides which; until then the executor stays in dry-run, and a dry run needs no trade key.

Original options:

The assistant has not been told which cloud. Two parts, which can sit in different places:

* **The executor** needs a scheduler and a secret manager: a small scheduled job (for example AWS Lambda or ECS with EventBridge and Secrets Manager, or Google Cloud Run Jobs with Secret Manager) in the owner's account, with an alert channel. It should not live in this repository's CI secrets.
* **The learning and reporting agent** can be a scheduled cloud routine under the owner's Claude account that works on a clone of this repository with read-only data; it needs no exchange key at all.

## 7. Costs and honest expectations

* $250 earns little even if everything works: at a hoped-for 10% to 15% a year that is $25 to $37 a year, less fees and the cloud bill. **The pilot's value is proving the pipeline** (signal, sizing, guard, execution, reconciliation, prop-rule compliance), not the profit; scale follows the calendar.
* A trend swarm can lose in a regime unlike 2025-26. Past results here: holdout Sharpe 0.88, drawdown 19% (30 bps), research Sharpe 1.36 (optimistic).

## 8. Still open for the owner

1. The venue, after checking state availability, the exact fee tier and API terms (`docs/research/venue-comparison.md`, section "What the owner must check").
2. Where the live executor's scheduler runs (section 6), when phase 3 comes.
3. Creating the read-only key for phase 1 (the owner creates it and stores it; the assistant never sees it).
