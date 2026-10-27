# Pre-registration: P6 item 2 again, per-coin caps at cap divided by the number of coins (trial 158)

Written and committed 2026-10-27 **before** the variant was run. The 2026-10-27 audit (`rejected-revisit.md`, item 3) found that P6's per-coin caps sized each coin to 0.8 of the **whole account's** cap, so two correlated coins could together lose up to 1.6 times the cap in a day; "no item adopted" for item 2 was therefore partly a design flaw, not only a finding. The audit also noted that a smaller multiplier (0.3) meets the adoption rule on the same data; that value was found by looking at results, so it is **not** used here.

## The variant (fixed now)

Everything is as in `preregistration-p6-sizing.md` (the crypto trio, Coinbase daily bars with hourly worst points, 30 bps a side, Binance funding charged, the full 2019-06 to 2026-10 history, the 32-cell no-clock, static-floor decision sub-family, both P2 layers' guard as a backstop, the pessimistic bound deciding) except one number: each of the two coins' legs is sized by `min(1, 0.8 x (cap / 2) / L_t)`, where `L_t` is that coin's own largest one-day loss over the trailing 250 days (at least 60 days of history, else zero). With two legs each limited to 0.8 of half the cap, the account's worst day cannot exceed 0.8 of the cap even if both coins fall to their recent worst together. The multiplier 0.8 and the divisor 2 (the number of coins) are fixed here; nothing is tuned. One trial: **158**.

## Decision (fixed now)

Adopted only under P6's rule against the same baseline (the trio at 0.75x with both P2 layers, recomputed): pessimistic-bound weak-quartile funded survival strictly higher than the baseline's **and** pessimistic-bound weak-quartile pass rate no more than 0.05 below the baseline's. Also reported, descriptive: the same figures for P6's original item 2 (cap not divided) and for the baseline, the optimistic-bound pass rate, median days and funded income. Adoption would change the pilot's and the prop plan's sizing description, not any paper account, and needs the owner's word.

## What this cannot show

The same limits as P6: the hourly worst point is coarser than a tick path, 250 days of history can miss a larger loss, and the 2019-26 history is one regime. A divisor of 2 treats the coins as perfectly correlated, which they nearly are, so the variant is conservative by construction and is expected to lower the pass rate; the question is whether survival rises enough to pay for it under the pre-registered rule.
