# data-checker: a third kind of agent

`data-checker` reads a point-in-time dataset given as CSV text and returns the issues it violates, using the lab's own invariants: timestamps in UTC, `available_at` not before `event_time`, ordering and duplicates, finite values, positive prices and consistent open/high/low/close. The hidden suite has 43 cases (clean datasets, single-issue and multi-issue mutations, odd formats such as CRLF, whitespace, short rows and reordered columns). A reference solution and a frozen baseline live in `tests/fixtures/`.

| Step | exact_match | f1 |
|---|---|---|
| Baseline (trial 1, two of ten codes) | 0.326 | 0.286 |
| After one builder round (trial 2) | 1.000 | 1.000 |

Acceptance: `exact_match >= 0.95` and `f1 >= 0.98`. Passed in round 1 of a 6-round budget; red-team verdict: pass (13 fresh inputs of the reviewer's own all handled correctly); promoted by the owner on 2026-10-14.

## What it shows

- **The loop is cheap when the spec is precise.** The suite author wrote the rules into `spec.yaml` (and clarified whitespace, CRLF and short-row handling before training, because a case depended on them), and one builder round implemented all ten codes with a general ISO 8601 parser.
- **Spec gaps surface as judgment calls.** Date-only values count as `not_utc`, `-00:00` counts as UTC, and reduced forms (`YYYY-MM`, hour 24) count as unparseable. None changed the score, but the spec should say so if it matters to a user.
- **Minor gap:** a value such as `1e309` parses to infinity but is not flagged `non_finite_value`, which matches the spec as written.
- **A caution on the score.** A perfect first-round score on a suite written by the same session that wrote the spec is partly a measure of spec clarity. The hidden cases are generated from one reference solution, so they check agreement with it, not that its rules are the right ones.
