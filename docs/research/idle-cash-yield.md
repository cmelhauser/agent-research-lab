# Idle-cash yield: what exists, what it is worth, and when to build it

Researched 2026-10-23 for item 4 of `docs/PLAN-swarm-profit.md` (lane A). The variants study (`docs/research/results/variants-study.md`) found that the gate would gain about 4 points a year from interest on cash in a real account. This note asks whether the pilot can earn that on Binance.US and whether it is worth building.

## What was found

| venue | product | US access | evidence |
|---|---|---|---|
| Binance.US | USDC interest or Earn | **Not found.** Its pages and reviews describe trading, staking (with a 9.95% to 39.95% service fee on rewards) and no USDC interest product. | https://cryptoslate.com/crypto-exchanges/binance-exchange-review/ |
| Binance (global) | USDC Earn Flexible, promotional APR up to 5% to 7.7% | A different service; the sources do not say US customers may use it | https://tradersunion.com/news/brokers-news/show/3766285-binance-launches-usdc-earn-promotion/ |
| Alpaca (brokerage) | idle cash in T-bill ETFs such as BIL (the ETF sleeves already hold 50% BIL) | US residents, paper account working | `docs/PLAN-pilot-own-capital.md` section 12 |
| Tokenized T-bill funds | BUIDL, OUSG, USDY | not available to a small US retail account ($100,000 to $5,000,000 minimums, or non-US only) | same section |

## What it is worth at the pilot's size

The swarm is out of the market for part of the time, so cash averages about half of the account. At 4% that is about 2% of $250, **roughly $5 a year**, before any cost of moving the money. At $5,000 it is about $100 a year; at $50,000, about $1,000.

## Decision

* **Do not build anything now.** There is no verified yield product on the pilot's venue, and the gain at $250 is smaller than the risk and effort of moving cash between venues.
* **The ETF lane already earns it:** the Alpaca paper sleeves hold BIL as their cash leg, so the yield there is part of the paper results.
* **Revisit when the account passes about $5,000**, with these conditions written down first: the product must keep the cash instantly sellable (no lock-up), be offered to US residents in writing by the provider, carry no more risk than the exchange already carries (no lending of the balance), and the executor must count the product's balance as cash in its reconciliation, which needs a new adapter method and a mutation-tested change to the cash check.
* **Never** put the pilot's cash in a product that locks it or whose redemption can be suspended: the stop rules assume the cash is available to buy back with.
