# Developing swarm-complement

Load development bars (everything before 2023-01-01) only through the harness:

```python
from lab.research.dev import dev_bars, dev_report
from strategy import positions  # run from agents/swarm-complement/tools

bars = dev_bars()  # 4h BTC bars
print(dev_report(positions))  # Sharpe, drawdown, trades, folds won, on development data
```

`dev_intraday(symbol, interval)` also gives 5-minute, 15-minute and hourly bars for BTC, ETH, XRP and SOL, cut
at the same date, if you want to study a pattern before putting it into a 4h rule. The strategy itself gets only
the 4h bars as an argument and must not read files, data or the network: the eval rejects that, and the
positions must be identical for a bar whether or not later bars exist.

## What the score rewards

The score is not the strategy's own Sharpe. It is what the strategy adds to a swarm of 25 research agents
combined by a walk-forward gate, measured on 2023-2024 bars you cannot see:

- more Sharpe and a smaller maximum drawdown for the gate with your agent in the pool than without it;
- a penalty when its daily returns are correlated (above 0.6) with an existing agent;
- it must not lose money by itself (`own_sharpe >= 0`) and must not lose in downtrends
  (`down_trend_sharpe >= 0`: the days when the 60-day BTC return, known at the previous close, is negative;
  about a third of the validation days).

## What is known about the swarm (docs/research/results/swarm-threads.md)

Sixteen of its agents are price trend or trend-like macro filters and vote alike. They earn most of their Sharpe
when the 60-day trend is up and lose when it is down, which is the market this agent should not copy.
Long-or-flat only: shorting is not allowed here (negative targets are clipped to zero). Ideas that are not
trend following (mean reversion after capitulation, volatility-compression breakouts, staying flat) are worth
testing, but a rule that is merely flat in downtrends is what the volatility target already does.
