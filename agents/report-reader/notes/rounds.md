# Rounds

## Round 1
Hypothesis: baseline lacks verdict, typing, fences, escaped pipes, CRLF, pipe-less edges. Rewrote read_report.py generally (fence-aware scan, GFM-style table detection, typed cells). Checked the 3 dev examples plus ad hoc CRLF/fence/no-edge-pipe case. Choices: bullets count as verdict lines; 1,234 and 12% stay strings per spec.
