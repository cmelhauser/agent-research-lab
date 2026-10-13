"""The perpetual-market signal family (`lab research derivs` and `derivs-confirm`)."""

from __future__ import annotations

import argparse

import pandas as pd

from lab.data.store import Store
from lab.features import derivs
from lab.research import signal_study


def derivative_signals(bars: pd.DataFrame, store: Store) -> pd.DataFrame:
    """Every pre-registered perpetual-market hypothesis as a directional score per bar."""
    return derivs.derivative_signals(derivs.derivative_features(derivs.join_derivatives(bars, store)))


FAMILY = signal_study.Family(
    title="Perpetual-market signals",
    description=("Binance perpetual funding, open interest, long/short ratios, taker flow and basis"),
    signals=derivative_signals,
    command="derivs",
)


def derivs_report(store: Store, args: argparse.Namespace) -> str:
    """Development-period study of the perpetual-market hypotheses."""
    return signal_study.study_report(FAMILY, store, args)


def derivs_confirm_report(store: Store, args: argparse.Namespace) -> str:
    """Validation-period confirmation of the pre-registered perpetual-market leads."""
    return signal_study.confirm_report(FAMILY, store, args)
