# test-writer: a fourth kind of agent

`test-writer` turns a function's specification into test inputs. The spec gives typed parameter domains, constraints and a plain-text description that often states numeric thresholds. The grader runs the valid inputs against a hidden correct implementation and hidden buggy variants (mutation testing) and counts a variant as caught when its output, or a crash, differs from the correct one. The suite has 14 functions and 70 variants; a reference solution (0.943) and a frozen baseline (0.386) live in `tests/fixtures/`, and a test checks that every variant is killable by brute force.

| Step | mutation_score | validity |
|---|---|---|
| Baseline (trial 2: all-min, all-max and all-middle inputs) | 0.386 | 1.000 |
| After one builder round (trial 3) | 0.971 | 0.998 |

Acceptance: `mutation_score >= 0.90` and `validity >= 0.99`. Passed in round 1 of a 6-round budget; red-team verdict: pass (15 fresh mutants across five new specs, 14 caught); promoted by the owner on 2026-10-14.

## What the builder did

A general generator: domain edges, numbers parsed from the description and probed on both sides, relations between parameters (equal values), and a greedy choice of the 40 inputs that cover the most distinct behaviour.

## Known issues (not fixed, recorded in the ledger note)

- Equal values for two parameters of the same type are not checked against the second parameter's domain, so a rare input is invalid. That is why validity is 0.998, not 1.0.
- Thresholds on derived quantities (for example BMI = weight / height squared) are missed: one hidden BMI variant survives, as with the reference solution.

## What it shows

- **A mutation-score grader needs no oracle from the agent.** The agent only chooses inputs; the hidden reference supplies expected behaviour. That makes the task gradable and hard to game.
- **Suite and agent were again written by the same session**, so the score partly measures how well the spec describes what the grader rewards. The reference solution and the red-team's fresh specs are the independent checks.
