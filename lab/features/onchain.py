"""BTC on-chain features for spot bars: valuation, exchange flows, network growth, mining.

CoinMetrics' daily on-chain metrics (`lab data coinmetrics-onchain`) are joined to each bar
as the latest day known strictly before the bar's close (`pit.asof_join`). The store treats a day
as available two days after it starts (one extra day for the provider to finish it), because
on-chain series are reconstructed and can be revised after publication; the store keeps the first
value *we* fetched, which is not necessarily the first value *published*, so backtests on this
data are somewhat optimistic and should be read that way.
"""

from __future__ import annotations

import pandas as pd

from lab.data.market import ONCHAIN_METRICS
from lab.data.pit import asof_join
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.features.scoring import rolling_z

ONCHAIN = "coinmetrics/onchain/btc"
COLUMNS = tuple(ONCHAIN_METRICS.values())
MONTH = 180  # 4-hour bars in thirty days


def join_onchain(bars: pd.DataFrame, store: Store) -> pd.DataFrame:
    """`bars` with the latest known daily on-chain columns attached (NaN before the data starts)."""
    decisions = bars[[AVAILABLE_AT]].rename(columns={AVAILABLE_AT: "decision"})
    features = store.read(ONCHAIN)[[EVENT_TIME, AVAILABLE_AT, *COLUMNS]]
    joined = asof_join(decisions, "decision", features, "onchain")
    out = joined[[f"onchain_{c}" for c in COLUMNS]]
    out.columns = list(COLUMNS)
    return pd.concat([bars, out.set_axis(bars.index)], axis=1)


def onchain_features(joined: pd.DataFrame) -> pd.DataFrame:
    """Causal features from the columns added by `join_onchain`."""
    netflow = joined["exchange_inflow"] - joined["exchange_outflow"]
    return pd.DataFrame(
        {
            "mvrv_z": rolling_z(joined["mvrv"]),
            "netflow_z": rolling_z(netflow),
            "supply_change_z": rolling_z(joined["exchange_supply"].pct_change(MONTH)),
            "active_change_z": rolling_z(joined["active_addresses"].pct_change(MONTH)),
            "hash_change_z": rolling_z(joined["hash_rate"].pct_change(MONTH)),
            "fee_z": rolling_z(joined["fees_btc"]),
        },
        index=joined.index,
    )


def onchain_signals(features: pd.DataFrame) -> pd.DataFrame:
    """The pre-registered on-chain hypotheses as directional scores (positive means bullish).

    Written down before any test was run. The study reports the measured sign of each.
    """
    return pd.DataFrame(
        {
            "mvrv_contrarian": -features["mvrv_z"],
            "exchange_netflow": -features["netflow_z"],
            "exchange_supply_drain": -features["supply_change_z"],
            "network_growth": features["active_change_z"],
            "hash_momentum": features["hash_change_z"],
            "fee_demand": features["fee_z"],
        },
        index=features.index,
    )
