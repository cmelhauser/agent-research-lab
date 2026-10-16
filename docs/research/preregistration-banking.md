# Pre-registration: a profit-banking rule on the shadow candidate (simulation)

Written and committed before the simulation was run. Date: 2026-10-16. Follows `docs/research/cash-and-profit-banking.md`. This is an accounting simulation of what banking part of the gains does to total wealth, not a search for edge, so it adds **no trials**. It uses the shadow candidate's pre-2025 daily net returns (`btc+eth-ensemble`, 2016-05-18 to 2024-12-31, 10 bps per side). **The 2025+ data is not read.**

## Setup

Start with 10,000 USD in the trend sleeve (the candidate's returns). A bank balance starts at zero and earns the effective federal funds rate (`fred/EFFR`, first-release values, known only after their `available_at`) as a stand-in for T-bills or savings. Banking happens on the last day of each calendar quarter, using that day's closing values. Nothing is ever moved from the bank back to the sleeve, except in rule 4.

## Rules (fixed)

1. `none`: no banking (the benchmark).
2. `bank-25`: if the sleeve is above its high-water mark (its value just after the previous banking date, starting at 10,000), move 25% of the excess to the bank and set the mark to the sleeve's new value.
3. `bank-50`: the same with 50%.
4. `rebalance-50`: restore a 50/50 split between sleeve and bank at each quarter end (money moves both ways, so this tops the sleeve up after losses).

## Reported

For each rule, from three start dates (the first date, 2017-12-17 and 2021-11-10, the last two being the BTC cycle peaks, shown only to illustrate how much the start date matters; both are hindsight choices): final total wealth as a multiple of the start, total CAGR, maximum drawdown of total wealth, the lowest total wealth reached as a multiple of the start (the floor in practice), the final bank balance and the final sleeve value. All end on 2024-12-31.

## What it cannot show

It uses one 8.5-year history in which the strategy did well, so it flatters the sleeve and understates how much banking would have cost. The bank rate is the fed funds rate, which a Coinbase balance does not earn. Taxes and transfer delays are ignored. No rule removes the risk of loss: the protected amount is only what has already been banked, and the bank itself carries bank and issuer risk.
