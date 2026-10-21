# Where to run the own-capital pilot: venue comparison

Compiled 2026-10-21 by web search at the owner's request ("find the best account for this type of trading, it does not have to be Coinbase"). Descriptive, no trials, no decision made by the lab. **Every figure below comes from a search result, not from an account, and most are secondary; the official fee page for each venue must be read before any money moves.** Not investment advice.

## What this kind of trading needs

* Spot BTC and ETH (and a USDC or USD quote), long or flat, no leverage.
* A daily rebalance with a 2% band: low turnover for a bot, but the incumbent rule alone turns over about 13 times its equity a year, so **fee per unit traded is the main cost**.
* A REST API with trade and read permissions that can be separated from withdrawal.
* Available to a US resident (the owner's state is not known to the lab).
* A small account ($250 to start), so no venue with a high minimum.

## Fee drag per year at the entry tier

Turnover 13x equity a year (the incumbent rule in the backtest; the swarm's 2% band should lower it, which the shakedown will measure). Drag = turnover x fee per side, before spread and slippage.

| venue | entry-tier maker / taker (source) | drag if all maker | drag if all taker |
|---|---|---|---|
| **Binance.US** | **0% / 0.02%** on every spot pair, announced 2026-04-22, no volume requirement, 5% off if paid in BNB ([official blog](https://blog.binance.us/zero-fee-trading/)) | 0% | 0.26% |
| Alpaca (crypto API) | 0.15% / 0.25%, from a 2023 schedule, so possibly stale ([Alpaca docs](https://docs.alpaca.markets/docs/crypto-fees)) | 1.95% | 3.25% |
| Gemini (ActiveTrader and API) | 0.20% / 0.40%, from a schedule dated February 2025; the 2026 pages did not load ([Gemini](https://gemini.com/fees/activetrader-fee-schedule)) | 2.6% | 5.2% |
| Kraken Pro | 0.40% / 0.80% at tier 1 on the official table; 0.30% / 0.60% from $2.5k of 30-day volume ([Kraken](https://kraken.com/features/fee-schedule)) | 5.2% | 10.4% |
| Coinbase Advanced | entry tier reported near 0.60% / 1.20% by secondary sources; Coinbase says it lowered spot fees; its own page returned an error | 7.8% | 15.6% |
| Coinbase Prime | institutional, reported minimum about $500,000, custom pricing; not available to this account | n/a | n/a |

Against a hoped-for return of 10% to 15% a year, a fee drag of 5% or more is most of the edge. On these numbers only Binance.US and, less clearly, Alpaca and Gemini leave room.

## Venue by venue

**Binance.US** (BAM Trading Services; the lab already uses its spot API and data archive as exchange #2).
* Cheapest by a wide margin on the published numbers. The announcement says there is no expiry but "fees subject to change"; One Click Buy and Sell is excluded (use the Advanced spot interface or the API).
* API: the community documentation lists `POST /api/v3/order` and a `/order/test` endpoint, a "Spot Trading" key permission and an optional IP whitelist. **Not confirmed from Binance.US's own developer docs; read them first.** Rate limits follow the global Binance pattern (HTTP 429 then an IP ban for repeat violations).
* Risks: not available in a list of states that secondary sources put at about 16 (Texas, New York and others are named; counts differ); the owner's state must be checked. Its regulatory history is heavy (Binance's 2023 settlement with the US Department of Justice; the SEC case was reported dismissed in 2025, unconfirmed here). Reports on USD deposit and withdrawal rails conflict (halted in 2023, reportedly restored in 2026), and complaint sites mention slow withdrawals. At $250 the exposure is small; it is a reason not to scale there without more evidence, and to keep only the pilot's funds on the exchange.

**Alpaca** (broker-API first).
* Built for programmatic trading; fees are tiered by 30-day volume. The schedule found is from 2023. Paper-trading availability for crypto in the US was not confirmed by this search. If it exists, it would let the executor be rehearsed for real against a venue's own sandbox, which the other venues may not offer.
* Custody and protection for crypto (it is not covered like securities) were not checked.

**Gemini.** A long-standing US-regulated exchange with an API fee schedule shared with ActiveTrader. The stablecoin pair USDC/USD is nearly free (0% maker, 0.01% taker) but is not a trading pair for BTC or ETH.

**Kraken.** Well regarded for API reliability, but the entry tier is expensive for this turnover.

**Coinbase.** The lab's #1 venue for data and paper prices, and a familiar custodian. Without volume the entry fees look too high for a rule that rebalances often.

## A venue-independent way to hold the choice open

The executor is built against a small broker interface (balances, place order, order status, fills, cancel) with one adapter per venue and a fake exchange for tests. Choosing or changing a venue is then one adapter plus the owner's key, not a redesign. Prices for the model stay the Coinbase daily candles the lab already stores; a different venue's quotes differ by a few basis points, which the realised-cost measure picks up.

## What the owner must check (the lab cannot)

1. Which of these venues is available in the owner's state, and for each the **exact fee tier shown in the account** (screenshot or text).
2. Whether the venue's API key can be created with **trading allowed and withdrawals disabled**, restricted to the cloud job's IP address, and the venue's current rate limits and minimum order sizes for the BTC and ETH pairs.
3. How USDC or USD gets in and out, and any fees on deposits and withdrawals.
4. How the venue reports trades for tax purposes.

## Recommendation (for the owner to accept or change)

Start with **Binance.US if it is available in the owner's state and the API and rails check out**, because the published fees are an order of magnitude below the others and the lab already depends on it for data. Keep **Alpaca** as the second choice (a clean API, possibly a paper environment), and decide with real fee screenshots. Treat any venue as a pilot venue: $250 now, no scaling until the withdrawal path has been exercised end to end (deposit, trade, withdraw a small amount) and the shakedown gate (realised cost at most 30 bps per side) has passed.
