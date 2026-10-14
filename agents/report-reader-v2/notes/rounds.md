# Rounds

## Round 1
Hypothesis: baseline lacks verdict, typing, fences, escaped pipes, CRLF, pipe-less edges. Rewrote read_report.py generally (fence-aware scan, GFM-style table detection, typed cells). Checked the 3 dev examples plus ad hoc CRLF/fence/no-edge-pipe case. Choices: bullets count as verdict lines; 1,234 and 12% stay strings per spec.

## Round 2
Hypothesis: verdict comes from a prose paragraph line, so list items (bullets, numbered) with bold must not win over later prose. Change: _NOT_PROSE regex excludes table rows and list items from verdict candidates. Real report verdicts precede bullets, so unchanged there.

## Round 3
Hypothesis: remaining miss is untested structure. Audited fences, tables and typing against the spec; only the ATX closing-hash title ("# T #") was unhandled. Stripped it. Kept the round 2 list-item exclusion (a list item is not a prose paragraph line). Checked ad hoc and lint.

## Round 1
Hypothesis: heading regex only matched single "#", so bold in "##".."######" headings became the verdict.
Change: heading regex now `#{1,6}`; title still only from level 1.
Checked: ad hoc text with bold in h2-h6 headings yields verdict from first prose line.
