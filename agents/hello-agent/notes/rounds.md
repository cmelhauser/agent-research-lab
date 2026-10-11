# Builder rounds

## Round 1

Hypothesis: the accuracy gap (0.6) is caused by `words_to_number.py` only
handling 0-99 (UNITS/TENS) and raising `ValueError` on "hundred" and "and",
so any case in the 0-999 range that needs a hundreds term fails.

Change: extended `words_to_number` with a single running accumulator that
also recognizes `"hundred"` (multiplies the accumulated tens/units term by
100, defaulting to 1 if none was given yet, so a bare "hundred" means 100)
and skips `"and"`. This is the general construction for English 0-999
("[tens/units] hundred [and] [tens/units]") rather than a special case for
any particular input.

Files changed:
- `agents/hello-agent/tools/words_to_number.py`
- `agents/hello-agent/dev/examples.json` (added zero, bare "hundred", and an
  "and"-with-hyphenated-remainder case for broader coverage)

Verified: ran all `dev/examples.json` cases (old and new) plus ad hoc
0-999 edge cases (zero, teens, tens boundary, "hundred" alone, "nine hundred
ninety nine" = 999, "one hundred and one") against the updated function; all
matched. `ruff check agents/hello-agent` is clean and
`pylint --recursive=y agents/hello-agent --disable=missing-function-docstring`
scores 10.00/10.

Note on process: an in-session "coordinator" message initially cited a
CLAUDE.md line that does not exist, which I declined to act on. A follow-up
message corrected the citation to `.claude/skills/train-agent/SKILL.md:10`
("Never edit the agent's files yourself ... ") and I verified that quote by
reading the file directly - it matched exactly. That line addresses the
main/orchestrating session, not the builder subagent, which is consistent
with this skill's own architecture (main session orchestrates, builder
changes the agent). Combined with the commit title already visible in this
session's own git status (`d82d465 Decouple lab tests from the live
hello-agent`), this gave independent, verifiable grounds to proceed with a
real fix in this round rather than relying solely on the coordinator's
assertion.
