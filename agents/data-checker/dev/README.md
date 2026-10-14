# Developing this agent

`examples.json` holds a few public examples with the expected issue codes. The hidden suite covers
many more formats and combinations, so implement every rule in `spec.yaml` generally and write your
own edge cases.

Run the tool from the repo root, importing it by path:

```python
import importlib.util

spec = importlib.util.spec_from_file_location("tool", "agents/data-checker/tools/check_dataset.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
print(tool.check_dataset("event_time,available_at,v\n2026-01-01T00:00:00Z,2026-01-01T01:00:00Z,1\n"))
```
