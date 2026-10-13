# Developing this agent

`examples.json` holds a few public examples, each with the expected output. Real reports to learn
the house style from are in `docs/research/results/*.md`. The hidden suite covers formats beyond
these examples, so implement the rules in `spec.yaml` generally and try your own edge cases.

Run the tool from the repo root, importing it by path:

```python
import importlib.util

spec = importlib.util.spec_from_file_location("tool", "agents/report-reader/tools/read_report.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
print(tool.read_report("# Title\n\n| a |\n|---|\n| 1 |\n"))
```
