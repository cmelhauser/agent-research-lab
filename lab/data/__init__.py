"""Point-in-time market and macro data: fetchers, a Parquet store, and look-ahead guards.

Every stored row carries two UTC timestamps:
  event_time    the period the value describes (e.g. a candle's open)
  available_at  when the value could first have been known (e.g. the candle's close)
Features may only be joined on available_at, strictly before the decision time.
See docs/research/quant-validation.md (look-ahead guardrails).
"""
