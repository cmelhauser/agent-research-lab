# regex-synth: a seventh kind of agent

`regex-synth` writes a regular expression from examples. `synth(positives, negatives)` takes strings the pattern must match and strings it must not, and returns a Python pattern applied with `re.fullmatch`. The hidden target languages are sequences of runs of digits, lowercase or uppercase letters with a length range, fixed text, and a choice between a few separator characters (phone numbers, dates, ids, versions, file names). The suite has 54 cases over 27 languages (two example draws each). The examples show the shortest and longest run lengths, and the pattern is checked on about 220 hidden strings, members and near-misses (a character deleted, inserted, replaced or swapped, a run too long or short). A case counts as solved only if every one is classified correctly, and each match has a 0.2 second limit. A reference inducer (`tests/fixtures/regex_synth_reference.py`) solves all 54 and a frozen baseline (`tests/fixtures/baseline_synth.py`, which lists the positives) solves none.

| Step | solve_rate | mean_accuracy |
|---|---|---|
| Baseline (matches exactly the positives) | 0.000 | 0.545 |
| After one builder round | 1.000 | 1.000 |

Acceptance: `solve_rate >= 0.85` and `mean_accuracy >= 0.98`. Passed in round 1 of a 6-round budget; red-team verdict: pass; promoted by the owner.

## What it shows

- **What the builder wrote:** `tools/synth.py` splits each positive into digit, lowercase and uppercase runs and single other characters, learns the length range of each run, keeps text that is identical in every positive as fixed text, turns a varying separator into a small set, and uses the negatives only to check the result before falling back to listing the positives.
- **Red-team:** no hard-coded targets, evals hash unchanged, and 11 new languages written by the reviewer (33 cases) all scored 1.0.
- **Known limit:** two adjacent variable-length runs of the same kind fall back to looser or listed patterns. The spec does not describe such languages.
- **Caution on the perfect score.** The same session wrote the spec, the suite and the reference, and the targets are built from the same part family the spec describes, so 1.0 measures how well the builder read the spec. This is the easiest suite of the seven: both `program-repair` and `regex-synth` passed in one round.
