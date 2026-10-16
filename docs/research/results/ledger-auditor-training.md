# ledger-auditor: a fifth kind of agent

`ledger-auditor` audits an agent's `ledger.jsonl` against the lab's own lifecycle rules and returns finding codes: unreadable lines, records out of order, illegal status moves, promotion without a reviewed pass, evals before an eval lock, trial-number gaps, reviews of trials that never ran, overlapping training runs and a second holdout. The hidden suite has 44 cases: the real ledgers in the repository, the same ledgers with faults injected (a dropped lock, a corrupted line, a swapped pair, a duplicated eval, a removed review and so on), and hand-made ledgers. A reference solution and a frozen baseline are in `tests/fixtures/`.

| Step | exact_match | f1 |
|---|---|---|
| Baseline (trial 2: only `bad_json` and `eval_before_lock`) | 0.409 | 0.205 |
| After one builder round (trial 3) | 1.000 | 1.000 |

Acceptance: `exact_match >= 0.95` and `f1 >= 0.98`. Passed in round 1 of a 6-round budget; red-team verdict: pass; promoted by the owner on 2026-10-16.

## What it shows

- **The lab audits itself.** All eleven real ledgers in the repository audit clean under the reference solution, and a test checks the reference's transition table against `lab/ledger.py`, so the auditor and the lab cannot drift apart unnoticed. The test that audits the real ledgers will fail if a future ledger breaks a lifecycle rule, which is the point.
- **Judgement calls the spec leaves open:** a bool never counts as a trial number; a status record with no `status` field is `unknown_status`; a ledger with no valid records gets no `missing_registration`. None changed the score.
- **Caution on the perfect score.** The same session wrote the spec, the suite and the reference, so a 1.0 in one round partly measures how clear the spec is. The injected-fault cases are derived from the reference's own rules.
