## Round 1
Hypothesis: baseline only does ISO; implement all listed formats.
Change: tools/extract.py rewritten as prioritised regex patterns (ranges, month names, year-first, numeric) plus optional time/zone suffix; impossible dates dropped.
Checked: 21 dev examples (9 new) all pass; lint clean.
Known gaps: 2-digit years only with slashes/month names; a comma after a date followed by a time is read as a joiner.
