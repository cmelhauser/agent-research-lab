# Written questions for the eligible firms (drafts; nothing has been sent)

Drafted 2026-10-20 for the owner to send, or to have the lab send only on the owner's word. The corrected allocator (`docs/research/results/prop-allocator.md`) says a prop attempt is worth about break-even, and **the sign is decided by terms no public page states**. Each question below names the model parameter its answer replaces. Record every answer, with the date, the channel and the person, in the table at the end; an answer on a marketing page or in a chat bot does not count, and a verbal answer is worth writing back to the firm as a confirmation.

## Questions common to both firms

1. **US eligibility.** I am a resident of the United States. May I buy and trade this evaluation, through which platform and exchange, and are there instruments, features or payout methods I cannot use? (HyroTrader routes through Bybit or BloFin, and Bybit's API is geo-blocked for US users; the pages read do not say.) *Updates: whether the firm is eligible at all.*
2. **Funding and swap.** For a long BTC or ETH perpetual position held open for 30 days, what funding or swap is charged, at what rate and interval, on which notional, and is it applied during the evaluation as well as on the funded account? Is a swap-free option available? *Updates: the funding adjustment in the allocator (now the Binance rate, 8.6% a year of the held notional).*
3. **Fees and slippage.** What commission and spread apply on BTCUSD and ETHUSD market orders, and are fills at the exchange's price or the firm's own feed? *Updates: the 30 bps per side assumption.*
4. **Automation.** My orders come from my own trading rules, run by software I wrote, through your API or the exchange's, one order set per day plus an intraday flatten. Is that permitted in the evaluation and on the funded account, with any limit on order rate, and may the software run unattended? *Updates: eligibility (automation must be allowed in writing).*
5. **Fee refund.** Is the evaluation fee refunded, when, and under what conditions (first payout, passing, a minimum profit)? *Updates: the refund lever (+$70 to +$90 per attempt).*
6. **Payouts.** What is the payout schedule, the minimum and maximum per request, the profit split and when it can rise, how long do payouts take in practice, and under what conditions can a payout be reduced, delayed or voided? *Updates: the payout cap and the survival of income in the value formula.*
7. **Daily limit and floor.** Is the daily loss limit measured against the start-of-day balance or equity, what time does the day reset, does it count floating losses and fees, and is the floor static for the funded stage too? *Updates: the cap basis and reset times the simulator cannot see.*
8. **Rule changes.** Can rules, fees or payout terms change after I buy an evaluation, and with what notice?

## HyroTrader only

9. Funded accounts allow margin of at most 25% of the balance and notional of at most 2x: does this apply during the evaluation, and is a position sized at 1x notional on a $25,000 account always allowed?
10. Do the two-step phases have any minimum trading days or consistency rule beyond the 40%-of-target day limit during evaluation?

## Velotrade only

11. The first two payouts are capped at 20 times the fee: confirm how that applies to a $25,000 or $50,000 account and whether it removes the profit split on the excess.
12. The overnight swap is listed at 0.05%: is it charged on the notional every night including weekends, and is it the same on funded accounts?

## Answers found on the firms' own websites (2026-10-23, no email needed)

Several of the questions above are answered by the firms' public FAQ pages. These are the firm's own words (marked F) or a third party's (marked T, to be confirmed). Questions still open after this read are listed at the end.

| firm | question | answer | source |
|---|---|---|---|
| HyroTrader | 1 US eligibility | F: "The U.S. and the U.K. are not on that list [of prohibited jurisdictions], so you can join from either country." The Tealstreet and Tiger terminals are not available to US traders; a Bybit or BloFin challenge also needs that exchange's own terms to allow you; the Hyro platform needs no exchange account and is the route for those who cannot use an exchange. | https://www.hyrotrader.com/faq/platform/which-countries-are-allowed-to-join-hyrotrader-can-i-join-from-the-usuk/ |
| HyroTrader | 4 Automation | F: "Yes. HyroTrader allows trading bots, as long as the strategy is your own." Bots connect through the API of the challenge platform (Bybit demo API, the Hyro platform, or BloFin demo API). Copy trading, ready-made bots running someone else's strategy, account mirroring and external signal providers are not allowed. Non-compliant setups "may lead to an account review, account restrictions or disqualification". T (conflicting, unconfirmed): third-party bots only after funding; HFT, grid and martingale banned. | https://www.hyrotrader.com/faq/hyrotrader-account/can-i-use-trading-bots-or-signal-bots-during-the-challenge-or-on-a-funded-account/ |
| HyroTrader | 5 Fee refund | F: the fee is a "Refundable Challenge Deposit", returned as a separate crypto transaction in the same payout cycle as the first profit split. Eligibility conditions and the amount for each size are not on the page read. | https://www.hyrotrader.com/faq/hyrotrader-account/is-the-refundable-challenge-deposit-returned-together-with-my-first-payout/ |
| HyroTrader | 6 Payouts | T only: 80% split rising to 90%, on demand, USDT or USDC, minimum $100, each payout capped at 5% of the starting balance (whether the excess is carried or forfeited is disputed); processing 12 to 48 hours. | https://cryptoslate.com/prop-firms/hyrotrader-review/ |
| HyroTrader | 7 Daily limit | T only, conflicting: 4% (one-step) or 5% (two-step); reset at a fixed UTC hour not given; trailing or fixed disputed. | https://propfirmmap.com/firms/14775/summary |
| Velotrade | 1 US eligibility | Not stated on the pages read (operator is Velotrade Re Limited, Hong Kong; disputes by HKIAC arbitration). | https://velotrade.com/faq |
| Velotrade | 4 Automation | F (the firm's own report) and T: EAs, bots and API-connected strategies are permitted. The rules page has an "API & algo trading" section whose text did not load. | https://velotrade.com/reports/algo-trading-rules |
| Velotrade | 5 Fee refund | Nothing found. | |
| Velotrade | 6/7 | F (plan cards): daily loss 4% (Classic 1-Step), 5% (2-Step), 3% (Pro 1-Step); maximum drawdown 7%, 10% and 3% (Pro: static). "No consistency rule." Split 80% to 90% (+20% add-on). Payouts "within 24 hours". Basis and reset time not stated. | https://velotrade.com/rules |

**What this changes.** HyroTrader is the first firm where the two things that decide eligibility are both answered by its own pages: US residents may join and bots with your own strategy are allowed. The refundable deposit is a stated lever: the allocator's refund row moves the $50k attempt from about -$10 to about +$53 per attempt (`docs/research/results/prop-allocator.md`), which is still near break-even and rests on a pass rate of about 25%. Velotrade stays unconfirmed on US access and refunds, and its 18%-a-year swap still prices it below HyroTrader.

**Still open after the website read (needs the firm in writing):** HyroTrader's refund conditions and amounts; the daily-loss reset hour and whether the floor trails on the Hyro platform; the exact payout cap and carry rule; whether an hourly flatten pattern counts as high-frequency; Velotrade's US eligibility, refund and swap on funded accounts.

## Before any demo

A demo or trial account at the firm is useful only if it uses the same platform, instruments, fee and funding schedule as the paid account; ask whether the demo does, and whether its fills are simulated by the firm.

## Answer log

| date | firm | question | answer | channel and person | changes the model how |
|---|---|---|---|---|---|
| | | | | | |
