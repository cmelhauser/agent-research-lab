# Developing this agent

`examples.json` holds a few public texts with the correct answers, and `check_examples.py` scores
`tools/extract.py` on them:

```bash
.venv/bin/python agents/datetime-extractor/dev/check_examples.py
```

The hidden suite has about 160 other texts. Every kind of date, time and time zone it can contain is listed in
the goal in `spec.yaml`, and so are the things that must not be returned. Think about which formats the
examples do not show, how the same digits can be read two ways, what a time zone does to the output, and what a
distractor looks like to a pattern that is too loose. Add your own examples here to test each rule.
