"""Anomaly detection for sensor streams and meter data.

Two layers: a rolling z-score per signal (explainable, what an engineer would set up)
and an IsolationForest over all signals jointly (catches combinations).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest


def rolling_z(s: pd.Series, window: int = 72) -> pd.Series:
    mu = s.rolling(window, min_periods=window // 2).mean().shift(1)
    sd = s.rolling(window, min_periods=window // 2).std().shift(1)
    return (s - mu) / sd.replace(0, np.nan)


def health_scores(df: pd.DataFrame, signals: list[str], group: str = "asset",
                  train_frac: float = 0.4, seed: int = 0) -> pd.DataFrame:
    """Fit IsolationForest on the early, assumed-healthy part of each asset, score the rest."""
    out = []
    for asset, g in df.groupby(group):
        g = g.sort_values("time").copy()
        cut = int(len(g) * train_frac)
        iso = IsolationForest(n_estimators=200, contamination=0.01, random_state=seed)
        iso.fit(g[signals].iloc[:cut])
        g["iso_score"] = -iso.score_samples(g[signals])          # higher = stranger
        thr = np.quantile(g["iso_score"].iloc[:cut], 0.99)
        g["iso_alarm"] = g["iso_score"] > thr
        g["z_max"] = pd.concat([rolling_z(g[s]).abs() for s in signals], axis=1).max(axis=1)
        g["z_alarm"] = g["z_max"] > 4
        # Persistent alarm: 6 of the last 12 hours flagged, to stop single-spike noise.
        g["alarm"] = (g["iso_alarm"].rolling(12).sum() >= 6)
        out.append(g)
    return pd.concat(out, ignore_index=True)
