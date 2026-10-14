# Developing this agent

Load development bars (everything before 2023-01-01) only through the harness:

```python
from lab.research.dev import dev_bars, dev_report
from strategy import positions  # run from agents/ict-bot-liquidity/tools

bars = dev_bars()  # 4h BTC bars
print(dev_report(positions))  # Sharpe, drawdown, trades, folds won, on development data
```

Don't read market data any other way. `tools/strategy.py` must define `positions(bars)` and may import
`lab.features.ict` (detectors, `IctParams`) and `lab.research.regime` (causal GARCH). It must not read
files, data or the network itself: the eval suite rejects that, and it must give identical positions
for a bar whether or not later bars exist.

`tools/strategy.py` must also define `ablations()`: a dict mapping a layer name to a `bars -> positions`
function that is the full strategy with exactly one stage of the sweep -> shift -> timed-entry sequence
removed. `dev/check_strategy.py` prints each ablation's development Sharpe next to the full strategy's,
as a (free, uncounted) proxy check that every layer is pulling its weight -- the real bar the goal sets
is the validation Sharpe the eval suite scores, which this can only approximate.
