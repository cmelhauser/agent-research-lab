"""Eval suite for swarm-complement: what the strategy adds to the swarm's gate on the validation days.

The scoring logic is lab.backtest.complement.evaluate, which is unit-tested; this file is locked by hash so a
trained agent cannot change how it is scored.
"""

from pathlib import Path

from lab.backtest.complement import evaluate as score


def evaluate(agent_dir: Path) -> dict[str, float]:
    """Complementarity metrics on the validation period (2023-01-01 to 2025-01-01)."""
    return score(agent_dir)
