# Developing this agent

Load development bars (everything before 2023-01-01) only through the harness:

```python
from lab.research.dev import dev_bars, dev_report
from strategy import positions  # run from agents/ict-crypto-bot/tools

bars = dev_bars()  # 4h BTC bars
print(dev_report(positions))  # Sharpe, drawdown, trades, folds won, on development data
```

Don't read market data any other way. `tools/strategy.py` must define `positions(bars)` and may import
`lab.features.ict` (detectors, `IctParams`) and `lab.research.regime` (causal GARCH). It must not read
files, data or the network itself: the eval suite rejects that, and it must give identical positions
for a bar whether or not later bars exist.

This agent is regime-first: `tools/strategy.py` keeps sizing (volatility targeting / regime gate),
direction (a higher-timeframe bias resampled from the 4h bars) and entry timing (ICT's OTE pullback)
as three separate, composable layers (`_position_pipeline`), and `ablations()` turns each off in turn
so the eval can confirm every layer actually helps.

