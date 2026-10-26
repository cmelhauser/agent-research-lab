"""Which macro and crypto-wide series lead BTC? Granger-style F-tests.

All series are put on one daily panel indexed by decision time (the moment a
BTC daily bar closed). Macro values are the latest first-release values known
strictly before that moment (`pit.asof_join`), so the panel cannot contain
anything that was not yet published. Only training data is used.

Row t holds the BTC return of bar t and the macro values known before bar t
began, so a predictor's lag 0 is already usable. The tests therefore include lag 0
of each predictor, unlike the textbook Granger test, which starts at lag 1 and
would throw away the freshest day. Each test regresses BTC on its own lags
(restricted) and then adds the predictor's lags (full), and compares the two
with an F-test. This is the BTC equation of a VAR.

Limitation: macro series don't change on weekends and holidays while BTC does,
so those days contribute zero macro change. Treat the results as exploratory.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm

from lab.data.pit import asof_join
from lab.data.store import AVAILABLE_AT, EVENT_TIME, Store
from lab.research.split import training
from lab.research.stats import benjamini_hochberg

BTC_DAILY = "coinbase/candles/BTC-USD/86400"
STABLECOINS = "defillama/stablecoins/total"
# panel column -> (FRED series, transform). Monthly series (M2, CPI) are too coarse for a daily panel.
FRED_SERIES = {
    "dollar": ("DTWEXBGS", "logdiff"),
    "nasdaq": ("NASDAQCOM", "logdiff"),
    "vix": ("VIXCLS", "logdiff"),
    "us2y": ("DGS2", "diff"),
    "us10y": ("DGS10", "diff"),
}
MAX_LAG = 5


def transform(level: pd.Series, how: str) -> pd.Series:
    """Change in a level series: log difference for prices, plain difference for rates."""
    return np.log(level).diff() if how == "logdiff" else level.diff()


def _known_level(decisions: pd.DataFrame, features: pd.DataFrame, column: str, name: str) -> pd.Series:
    """The latest value of `column` known strictly before each decision, named `name`."""
    joined = asof_join(decisions, "decision", features[[EVENT_TIME, AVAILABLE_AT, column]], name)
    return joined[f"{name}_{column}"]


def daily_panel(store: Store) -> pd.DataFrame:
    """BTC return plus macro and stablecoin changes, one row per BTC daily close."""
    btc = training(store.read(BTC_DAILY))
    decisions = pd.DataFrame({"decision": btc[AVAILABLE_AT]})
    panel = pd.DataFrame({"btc": np.log(btc["close"]).diff().to_numpy()})
    for name, (series, how) in FRED_SERIES.items():
        level = _known_level(decisions, store.read(f"fred/{series}"), "value", name)
        panel[name] = transform(level, how).to_numpy()
    supply = _known_level(decisions, store.read(STABLECOINS), "supply_usd", "stable")
    panel["stablecoins"] = transform(supply, "logdiff").to_numpy()
    panel.index = pd.DatetimeIndex(decisions["decision"])
    return panel.dropna()


def lead_pvalue(panel: pd.DataFrame, causes: list[str], lags: int) -> float:
    """F-test p-value that `causes` (lags 0..lags-1) add to BTC's own `lags` lags."""
    own = pd.DataFrame({f"btc_l{k}": panel["btc"].shift(k) for k in range(1, lags + 1)})
    extra = pd.DataFrame({f"{c}_l{k}": panel[c].shift(k) for c in causes for k in range(lags)})
    data = pd.concat([panel["btc"].rename("y"), own, extra], axis=1).dropna()
    restricted = sm.OLS(data["y"], sm.add_constant(data[own.columns])).fit()
    full = sm.OLS(data["y"], sm.add_constant(data[[*own.columns, *extra.columns]])).fit()
    return float(full.compare_f_test(restricted)[1])


def best_lag(panel: pd.DataFrame, causes: list[str], max_lag: int) -> tuple[int, float]:
    """The lag count with the smallest p-value, and that p-value times `max_lag` (Bonferroni)."""
    by_lag = {lags: lead_pvalue(panel, causes, lags) for lags in range(1, max_lag + 1)}
    lags = min(by_lag, key=by_lag.__getitem__)
    return lags, min(1.0, by_lag[lags] * max_lag)


def lead_table(panel: pd.DataFrame, max_lag: int = MAX_LAG) -> pd.DataFrame:
    """Does each series help predict BTC returns beyond BTC's own past?

    `q` corrects across all series for the false discovery rate. Only
    series-to-BTC is tested: the one-day publication lag applied to macro data
    would make BTC appear to lead them, which is an artefact of timing.
    """
    rows = []
    for cause in [c for c in panel if c != "btc"]:
        lags, p = best_lag(panel, [cause], max_lag)
        rows.append({"cause": cause, "lags": lags, "p": p})
    table = pd.DataFrame(rows)
    table["q"] = benjamini_hochberg(table["p"].tolist())
    return table


def joint_lead(panel: pd.DataFrame, max_lag: int = MAX_LAG) -> tuple[int, float]:
    """Do all the other series together help predict BTC?"""
    return best_lag(panel, [c for c in panel if c != "btc"], max_lag)
