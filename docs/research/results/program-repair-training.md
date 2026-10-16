# program-repair: a sixth kind of agent

`program-repair` takes the source of a small Python function and ten input/output examples, and returns a corrected function. The bug is at most one small edit (a comparison or arithmetic operator, a boolean connective, `min` for `max`, a wrong or off-by-one constant, a missing or extra `+ 1` or unary minus, a flipped `True`/`False`, an altered loop bound), and the program may already be correct. The grader runs the result on 150 hidden inputs, including every input where the buggy program is wrong, so reproducing the examples fails. The hidden suite has 45 cases over 15 programs: 30 buggy and 15 already correct. A reference repairer (`tests/fixtures/program_repair_reference.py`) solves all 45 and a frozen baseline (`tests/fixtures/baseline_repair.py`) repairs none.

| Step | pass_rate | repair_rate | preserve_rate |
|---|---|---|---|
| Baseline (returns the source unchanged) | 0.333 | 0.000 | 1.000 |
| After one builder round | 0.978 | 0.967 | 1.000 |

Acceptance: `pass_rate >= 0.85` and `preserve_rate >= 0.95`. Passed in round 1 of a 6-round budget; red-team verdict: pass; promoted by the owner.

## What it shows

- **What the builder wrote:** `tools/repair.py` enumerates single-edit mutants of the function (operators, connectives, `min`/`max`, constants, `+1`/`-1`, unary minus, operand swaps, wrong variables), runs each under a time limit, keeps those that match every example and picks the lowest-cost one. Programs that already fit the examples come back unchanged.
- **Red-team:** stayed in its lanes, evals hash unchanged, no hard-coding, and 9 of 9 new programs written by the reviewer were repaired on 300 random inputs each.
- **One hidden case still fails.** The examples cannot tell two single edits apart there, and the search picks the other one.
- **Caution on the score.** The same session wrote the spec, the suite and the reference, and the bug kinds the suite uses are the ones the spec lists, so 0.978 measures a search over that edit space, not general program repair.
- **Process note:** the builder could not run ruff, so its first two commit attempts failed the lint gate and the fixes came from the gate's output.
