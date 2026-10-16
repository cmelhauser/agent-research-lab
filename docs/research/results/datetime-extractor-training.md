# datetime-extractor: an eighth kind of agent

`datetime-extractor` finds the dates and times written in a text and normalises them (`YYYY-MM-DD`, or `YYYY-MM-DDTHH:MM[:SS]` with a UTC offset when a time zone is given). The hidden suite has 160 texts built from 14 date families (ISO, month-first and day-first numeric, year-first, two-digit years, month names with ordinals and abbreviations, weekday prefixes, ranges), 24-hour and 12-hour times, twelve named time zones and numeric offsets, mixed with distractors that must not be returned (version numbers, phone numbers, fractions, prices, IP addresses, impossible dates). Each text is scored by precision and recall of the returned list as a multiset. A reference extractor (`tests/fixtures/datetime_reference.py`) solves all 160 and a frozen baseline (`tests/fixtures/baseline_extract.py`, ISO dates only) scores F1 0.168.

| Step | f1 | exact_match |
|---|---|---|
| Baseline (ISO dates only) | 0.168 | 0.125 |
| After one builder round | 0.950 | 0.881 |

Acceptance: `f1 >= 0.92` and `exact_match >= 0.8`. Passed in round 1 of an 8-round budget; red-team verdict: pass; promoted by the owner.

## What it shows

- **This was meant to be the harder suite, and it still fell in one round.** The spec lists every format, so a builder that reads it can implement each one; what the suite really tests is care (a missed or invented date costs). The same session wrote the spec, the suite and the reference, so a high score partly measures how clear the spec is.
- **Red-team findings:** a general regex parser, no hard-coded cases or eval access, the builder touched only `tools/extract.py`, `dev/examples.json` and `notes/rounds.md`. Three strings in the public examples also appear among the hidden distractors (`192.168.1.1`, `2024-13-45`, `31/04/2024`), with no special-casing in the code.
- **Known gaps:** all-numeric dotted or hyphenated dates with a two-digit year (`14.02.21`, `03-05-24`) return nothing; a comma before a time is read as a joiner; cross-month ranges (`May 28-June 2`) are not handled; `10:00-11:00` could be read as an offset. These are the obvious targets for another round.
- **Limit of the review:** the guard stopped the red-team from running Python, so it traced the patterns by hand.
