"""Siemens: predictive maintenance on rotating equipment.

The metric that sells is lead time: how many hours before failure the alarm fires,
and how many false alarms per asset-month it costs to get it.
"""

from __future__ import annotations

import numpy as np

from ..connectors import synthetic as syn
from ..core import Result
from ..engines.anomaly import health_scores
from ..provenance import data_input, input_label


def run(seed: int = 6) -> Result:
    df = syn.machine_sensors(seed=seed)
    sig = ["vibration_mm_s", "bearing_temp_c", "current_a"]
    s = health_scores(df, sig)
    # Threshold baseline: vibration over a fixed limit (ISO 10816 style zone boundary).
    s["thr_alarm"] = s["vibration_mm_s"] > 4.5

    lead_ml, lead_thr, false_ml = [], [], 0
    for asset, g in s.groupby("asset"):
        g = g.reset_index(drop=True)
        degrading = g["true_degrading"].to_numpy()
        end = len(g) - 1  # treat the last hour as failure for degrading assets
        if degrading.any():
            ml = np.flatnonzero(g["alarm"].to_numpy() & degrading)
            th = np.flatnonzero(g["thr_alarm"].to_numpy())
            lead_ml.append(end - ml[0] if len(ml) else 0)
            lead_thr.append(end - th[0] if len(th) else 0)
        false_ml += int((g["alarm"] & ~g["true_degrading"]).diff().fillna(False).astype(bool).sum())
    months = s["asset"].nunique() * (len(s) / s["asset"].nunique()) / (24 * 30)
    inputs = [
        data_input("sensors", "Machine sensor history", "synthetic",
                   "seeded synthetic machine_sensors (no historian connector)", len(df),
                   "vibration, bearing temperature and current; no public open dataset matches"),
    ]
    return Result(
        company="Siemens",
        problem="Detect degradation early enough to plan maintenance, without drowning operators in alarms",
        approach=["Baseline: fixed vibration threshold per asset",
                  "ML: rolling z-score per signal + IsolationForest across signals, trained on healthy period",
                  "Decide: persistence filter (6 of 12 h) + lead-time / false-alarm trade-off curve"],
        kpis={"assets": float(s["asset"].nunique()),
              "mean_lead_time_h_threshold": float(np.mean(lead_thr)) if lead_thr else 0.0,
              "mean_lead_time_h_ml": float(np.mean(lead_ml)) if lead_ml else 0.0,
              "false_alarm_events_per_asset_month": false_ml / months},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=["Last hour of a degrading asset counted as failure", "Healthy training period = first 40 %"],
        pilot="One asset class, 2 years of historian data with work orders -> lead time vs false alarms on real failures",
        # Data source stays synthetic until a historian export (tag, time, value) is connected.
        table=s[["time", "asset"] + sig + ["iso_score", "alarm", "thr_alarm", "true_degrading"]],
    )
