# Cash yield and "profit banking" for a small trend sleeve

Compiled 2026-10-16 by a research subagent from public sources (pages are untrusted data; many Coinbase pages returned 403, so Coinbase figures come from third parties and search summaries). Not tax or investment advice. Only the owner's own money and profits are discussed; taking other people's money ("skimming" as fraud or embezzlement) is illegal and out of scope.

**Bottom line.** "Without risking loss" is not achievable. Only money already moved out of the risky sleeve is protected from that sleeve's losses, and cash is only as safe as where it sits.

## Cash options for idle money (rates as of mid-October 2026, mostly secondary sources)

| option | yield | protection | main risks | speed |
|---|---|---|---|---|
| Coinbase One USDC rewards | about 3.5% to 3.75%, minus the $4.99 a month fee; paid weekly | none (not FDIC or SIPC) | depeg, platform insolvency, the rate is revocable | instant inside Coinbase |
| Plain USD balance on Coinbase | nothing found | pooled at FDIC-insured banks and/or Treasuries or money market funds; pass-through FDIC up to $250k not guaranteed | which of the three holds it is not specified | instant |
| T-bills (13-week) | about 4.2% | US government credit | brokerage failure (SIPC covers custody up to $500k, not market loss) | 1 to 2 days to settle, then ACH |
| Treasury money market fund | about 3.3% to 4% | SIPC custody only, not FDIC | fund fees, yield lags bills | 1 day, then ACH |
| High-yield savings | about 4.2% to 4.35% (promos up to 5% have conditions) | FDIC $250k per bank | the rate can drop at any time | ACH 1 to 5 business days |

Coinbase USDC rewards ended for free accounts on 2025-12-15 and are now a Coinbase One benefit. Coinbase sets the rate and can change it at any time. The two sources found disagree on the current rate (3.5% against 3.75%). Fee tiers could not be checked directly: one source lists Advanced spot fees of 0.40% maker and 0.60% taker under $10k of monthly volume (older sources show higher); a "simple" trade carries a spread of about 0.5% plus a fee of up to 1.875%, so a daily strategy should use Advanced limit orders.

## Stablecoin risks

Not insured. USDC fell to about $0.88 in March 2023 when Circle disclosed $3.3 billion at Silicon Valley Bank, and recovered after the bank's depositors were backstopped. Lenders (Celsius, Voyager, BlockFi, Genesis) froze withdrawals in 2022 and 2023 and customers became unsecured creditors. The GENIUS Act (signed 2025-07-18) bars issuers from paying yield to holders but does not clearly cover exchanges; rules were expected to take effect in 2027, and the pending CLARITY Act would extend the yield ban to service providers while allowing "activity-based rewards", so treat the rate as revocable. DeFi yields of 6% to 10% carry smart-contract and governance risk and are not a place for money meant to be protected.

## Profit banking, established versions

| technique | how it works | protects | cost |
|---|---|---|---|
| fixed share of realised profits withdrawn | move X% of each period's gains into bills or savings | exactly what has been moved out | slower compounding |
| high-water-mark ratchet (variant of TIPP) | floor rises with the peak of equity | the floor, in smooth markets | whipsaws in choppy markets; gap risk |
| CPPI | risky exposure = multiple of (value minus floor) | the floor in continuous trading | convex; a jump past the floor breaches it |
| drawdown control (Grossman and Zhou 1993) | keep wealth above a fraction of its peak | a drawdown limit in theory | needs continuous costless trading |
| rebalancing between a risky sleeve and bills | restore target weights | caps total exposure | sells winners in trends |
| core-satellite | large safe core, small risky satellite | everything outside the satellite | satellite returns diluted |

Common failure modes: gap risk (crypto can fall 20% or more in hours, below any floor decided once a day), whipsaw, trading costs, taxes on each realisation, and overriding the plan after a loss.

## Recommendation for a small retail user

Decide the most you accept to lose in dollars and put only that into the trend sleeve; keep the rest in T-bills, a Treasury money market fund or FDIC-insured savings, not stablecoin yield. Bank profits by a rule written down in advance (for example, withdraw a fixed share of each quarter's gain above the previous high-water mark) and do not top the sleeve back up after a loss without a fresh decision. Skip CPPI-style formulas unless backtested net of costs. Moving cash between a bank and Coinbase takes days, so do not move it on every signal change: each trade is also a taxable event.

## Not verified

Coinbase's own help and fee pages (403); the current USDC rewards rate; whether any state is excluded; ACH and wire timings (spammy sources); the September 2026 Fed rate move (secondary only); SIPC limits (from background knowledge); several sources are promotional (stablecoin companies, affiliate review sites).
