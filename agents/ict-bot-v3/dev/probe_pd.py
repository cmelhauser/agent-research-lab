"""Probe a premium/discount size multiplier on dev data.

Usage: .venv/bin/python agents/ict-bot-v2/dev/probe_pd.py
"""

import numpy as np
from check_strategy import load_module

from lab.research.dev import dev_report


def main() -> None:
    """Sweep the damp strength and the extreme threshold."""
    module = load_module()
    base_fn = module.positions
    for thr in (0.5, 0.8, 0.95):
        for damp in (1.0, 0.5, 0.2):

            def pos(bars, thr=thr, damp=damp):
                feats = module.ict_features(bars, module.STRUCTURE_PARAMS)
                trend = module._held_trend(feats)
                rp = feats["range_position"].to_numpy()
                bad = ((trend > 0) & (rp > thr)) | ((trend < 0) & (rp < 1 - thr))
                return base_fn(bars) * np.where(bad, damp, 1.0)

            rep = dev_report(pos)
            print(thr, damp, round(rep["sharpe_annual"], 3), rep["trades"], round(rep["max_drawdown"], 4))


if __name__ == "__main__":
    main()
