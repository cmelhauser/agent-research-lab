"""Eval suite for ict-crypto-bot: validation-period backtest of tools/strategy.py.

The scoring logic is lab.backtest.acceptance.evaluate, which is unit-tested; this
file is locked by hash so a trained agent cannot change how it is scored.
"""

from pathlib import Path

from lab.backtest.acceptance import evaluate as score


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Metrics on the validation period (2023-01-01 to 2025-01-01)."""
    return score(agent_dir)
