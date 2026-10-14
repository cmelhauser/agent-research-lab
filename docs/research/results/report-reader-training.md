# report-reader: a second kind of agent

`report-reader` turns the lab's markdown reports into structured data (title, verdict sentence, typed tables). It is unrelated to trading and uses the same lab machinery: a hidden hash-locked suite of 37 cases (the real reports plus 25 adversarial formats), a reference solution kept out of the builder's reach in `tests/fixtures/`, builder rounds, a lane audit, a red-team review.

| Step | exact_match | cell_accuracy |
|---|---|---|
| Baseline (trial 1) | 0.108 | 0.122 |
| After 3 builder rounds (trials 2 to 4) | 0.946 | 1.000 |
| After correcting one defective case (trial 5) | 0.973 | 1.000 |

Acceptance: `exact_match >= 0.95` and `cell_accuracy >= 0.99`. Passed on trial 5; red-team verdict: pass; status `promoted` by the owner on 2026-10-14 (ledger note records the disclosed case fix and the known gap).

## What it shows

- **The loop works on a task with real generalisation pressure.** One rewrite round took the score from 0.108 to 0.946; the next two rounds changed nothing measurable and the plateau rule stopped the run.
- **A suite can be wrong.** The two remaining failures were a real bug (bold `##` headings taken as the verdict) and a defect in the suite: `no_edge_pipes` expected GitHub-style tables written without edge pipes not to be tables, which the spec never said. The suite author (the main session) corrected that one case and its reference, re-locked with a recorded reason, and the agent then passed. The red-team confirmed only that case changed. Treat this as a process risk: an eval was edited after a plateau, and it moved the score across the bar. It was justified here because the case contradicted the spec, and it is on the record in the ledger.
- **Known gap:** headings of level 2 to 6 that contain bold text become the verdict (`tools/read_report.py`).
