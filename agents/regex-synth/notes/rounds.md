## Round 1
Hypothesis: infer structure from positives. Change: tools/synth.py tokenises into digit/lower/upper runs and punctuation, learns {min,max}, fixed text, separator sets; negatives only validate, fallback to listing. Checked: dev practice 3/3 all-correct, lint clean.
