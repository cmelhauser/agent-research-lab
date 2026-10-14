"""The on-chain signal family (`lab research onchain` and `onchain-confirm`)."""

from __future__ import annotations

import argparse

import pandas as pd

from lab.data.store import Store
from lab.features import onchain
from lab.research import signal_study


def onchain_hypotheses(bars: pd.DataFrame, store: Store) -> pd.DataFrame:
    """Every pre-registered on-chain hypothesis as a directional score per bar."""
    return onchain.onchain_signals(onchain.onchain_features(onchain.join_onchain(bars, store)))


FAMILY = signal_study.Family(
    title="On-chain signals",
    description=(
        "CoinMetrics daily BTC on-chain metrics (MVRV, exchange flows and supply, activity, hash rate, fees)"
    ),
    signals=onchain_hypotheses,
    command="onchain",
)


def onchain_report(store: Store, args: argparse.Namespace) -> str:
    """Development-period study of the on-chain hypotheses."""
    return signal_study.study_report(FAMILY, store, args)


def onchain_confirm_report(store: Store, args: argparse.Namespace) -> str:
    """Validation-period confirmation of the pre-registered on-chain leads."""
    return signal_study.confirm_report(FAMILY, store, args)
