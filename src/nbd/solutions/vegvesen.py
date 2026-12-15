"""Statens vegvesen: where to spend the next safety krone.

They already have Risikokurve (ML risk per road stretch). The open question after
a risk map is the decision: which measures, where, under this year's budget. That is
an optimisation layer on top of their model, not a replacement for it.

Data: NVDB traffic accidents (type 570) from the connector when live or cached.
The NVDB connector returns a capped municipal extract; it supplies accident counts,
speed limits and AADT. Stretch length, curvature, tunnel, ice days and measure costs
are seeded assumptions and are labelled as such in the run's data inputs.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.optimise import knapsack_select
from ..provenance import data_input, input_label

NVDB_KOMMUNE = 1506   # Molde
NVDB_LIMIT = 500


def _segments_from_nvdb(acc: pd.DataFrame, seed: int) -> tuple[pd.DataFrame | None, dict]:
    """Turn real NVDB accident rows into road cells. Only fields present in NVDB are taken from it."""
    if "Ulykkesdato" not in acc.columns or len(acc) < 40:
        return None, {}
    dates = pd.to_datetime(acc["Ulykkesdato"], errors="coerce")
    valid = dates.notna()
    if int(valid.sum()) < 40:
        return None, {}
    latest = dates[valid].max()
    window_start = latest - pd.Timedelta(days=365.25 * 5)
    recent = acc.loc[valid & (dates >= window_start)].copy()
    if len(recent) < 40:   # short extract: use the full dated sample instead of one tiny window
        recent = acc.loc[valid].copy()
    recent["_date"] = dates.loc[recent.index]

    if "Historisk vegnummer" in recent.columns:
        road = recent["Historisk vegnummer"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    else:
        road = pd.Series("?", index=recent.index)
    if "Historisk kilometerverdi" in recent.columns:
        km = recent["Historisk kilometerverdi"].astype(str).str.replace(r"\.0$", "", regex=True).str.strip()
    else:
        km = pd.Series("?", index=recent.index)
    recent["_seg"] = road.replace("", "?") + "-K" + km.replace("", "?")
    recent["_id"] = recent["id"].astype(str) if "id" in recent.columns else recent.index.astype(str)

    if "ÅDT (Ny)" in recent.columns:
        aadt = pd.to_numeric(recent["ÅDT (Ny)"], errors="coerce")
    else:
        aadt = pd.Series(np.nan, index=recent.index)
    if "Fartsgrense" in recent.columns:
        speed = pd.to_numeric(recent["Fartsgrense"], errors="coerce")
    else:
        speed = pd.Series(np.nan, index=recent.index)
    med_aadt = float(aadt.median()) if aadt.notna().any() else 3000.0
    med_speed = float(speed.median()) if speed.notna().any() else 60.0

    agg = (recent.assign(_aadt=aadt.fillna(med_aadt), _speed=speed.fillna(med_speed))
           .groupby("_seg", sort=True)
           .agg(aadt=("_aadt", "mean"), speed_limit=("_speed", "mean"),
                accidents_5y=("_id", "size"), last_accident=("_date", "max"))
           .reset_index())
    n = len(agg)
    if n < 20:
        return None, {}
    agg["segment_id"] = "NV-" + agg["_seg"]
    rng = np.random.default_rng(seed + 13)
    agg["length_km"] = rng.uniform(0.5, 3.0, n).round(2)
    agg["curvature"] = rng.gamma(2.0, 0.6, n).round(2)
    agg["tunnel"] = rng.random(n) < 0.08
    agg["ice_days"] = rng.poisson(35, n)
    agg["measure_cost_mnok"] = rng.uniform(0.5, 12.0, n).round(2)
    agg["accidents_5y"] = agg["accidents_5y"].astype(float)
    meta = {
        "rows": len(recent),
        "segments": n,
        "from": recent["_date"].min().date().isoformat(),
        "to": recent["_date"].max().date().isoformat(),
        "median_aadt": med_aadt,
        "median_speed": med_speed,
    }
    cols = ["segment_id", "aadt", "speed_limit", "length_km", "curvature", "tunnel",
            "ice_days", "accidents_5y", "measure_cost_mnok"]
    return agg[cols], meta


def run(budget_mnok: float = 60.0, measure_effect: float = 0.30, seed: int = 5) -> Result:
    acc, src_acc = live.nvdb_objects("trafikkulykke", NVDB_KOMMUNE, NVDB_LIMIT)
    seg, meta = (None, {})
    if src_acc in ("live", "cache"):
        seg, meta = _segments_from_nvdb(acc, seed)
    if seg is None:
        seg = syn.road_segments(seed=seed)
        src_acc = "synthetic"
        inputs = [
            data_input("accidents", "Road accident records", "synthetic",
                       "seeded synthetic road_segments (NVDB unavailable)", len(seg),
                       "synthetic measures, covariates and costs"),
            data_input("costs", "Measure costs", "synthetic", "seeded uniform 0.5-12 MNOK per measure", len(seg)),
            data_input("covariates", "Road covariates", "synthetic",
                       "speed, length, curvature, tunnel and ice days", len(seg)),
        ]
        real_note = ""
    else:
        inputs = [
            data_input("accidents", "Road accident records", src_acc,
                       "Statens vegvesen NVDB API v4, traffic accidents (type 570), Molde", meta["rows"],
                       f"5-year window {meta['from']}..{meta['to']} from a capped {NVDB_LIMIT}-object extract"),
            data_input("speed_limit", "Speed limit", src_acc, "NVDB 570 accident attribute Fartsgrense", len(seg),
                       f"mean per road/km cell; missing values filled with median {meta['median_speed']:.0f} km/h"),
            data_input("aadt", "Annual average daily traffic", src_acc, "NVDB 570 accident attribute ÅDT (Ny)", len(seg),
                       f"mean per road/km cell; missing values filled with median {meta['median_aadt']:.0f}"),
            data_input("length_km", "Stretch length", "synthetic",
                       "seeded synthetic 0.5-3.0 km per road/km cell; length is not in the extract", len(seg)),
            data_input("costs", "Measure costs", "synthetic",
                       "seeded uniform 0.5-12 MNOK per measure; no measure catalogue connector", len(seg)),
            data_input("covariates", "Curvature, tunnel and ice days", "synthetic",
                       "seeded synthetic covariates for the Poisson model", len(seg)),
        ]
        real_note = (f"NVDB accident extract {meta['from']}..{meta['to']} ({meta['rows']} records) supplies accident counts, "
                     "speed limits and AADT; stretch length, curvature, ice days and measure costs are seeded assumptions")

    X = np.column_stack([np.log(seg["aadt"]), seg["speed_limit"] / 10, seg["curvature"],
                         seg["tunnel"].astype(int), seg["ice_days"] / 10])
    exposure = seg["length_km"].to_numpy()
    glm = PoissonRegressor(alpha=1e-3, max_iter=1000).fit(X, seg["accidents_5y"] / exposure, sample_weight=exposure)
    expected = glm.predict(X) * exposure

    # Empirical Bayes: shrink the observed count toward the model (regression-to-the-mean fix).
    k = 2.0
    w = k / (k + expected)
    seg["eb_risk_5y"] = w * expected + (1 - w) * seg["accidents_5y"]
    seg["benefit"] = seg["eb_risk_5y"] * measure_effect
    cost = seg["measure_cost_mnok"].to_numpy()

    pick = knapsack_select(seg["benefit"].to_numpy(), cost, budget_mnok)
    # Baseline: rank by raw accident count (what a black-spot list does), fill budget greedily.
    order = seg["accidents_5y"].sort_values(ascending=False).index
    base = np.zeros(len(seg), bool); spent = 0.0
    for i in order:
        if spent + cost[i] <= budget_mnok:
            base[i] = True; spent += cost[i]
    seg["selected"] = pick; seg["selected_blackspot"] = base
    assumptions = [f"Each measure cuts risk by {measure_effect:.0%} (replace with crash modification factors per measure type)",
                   "One measure per stretch; extend to a measure menu per stretch as a multiple-choice knapsack"]
    if real_note:
        assumptions.insert(0, real_note)
    return Result(
        company="Statens vegvesen",
        problem="Turn a risk map into a budget-constrained portfolio of safety measures",
        approach=["Baseline: black-spot list, rank by last 5 years' accident count",
                  "ML: Poisson GLM on traffic, speed, curvature, tunnel, ice days + empirical Bayes shrinkage",
                  "Optimise: 0/1 knapsack MILP, max avoided accidents under the budget"],
        kpis={"budget_mnok": budget_mnok,
              "avoided_accidents_5y_blackspot": float(seg.loc[base, "benefit"].sum()),
              "avoided_accidents_5y_optimised": float(seg.loc[pick, "benefit"].sum()),
              "segments_funded_blackspot": int(base.sum()), "segments_funded_optimised": int(pick.sum()),
              "budget_used_mnok": float(cost[pick].sum())},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=assumptions,
        pilot="Take Risikokurve output for one county + the measure catalogue with unit costs -> optimised 3-year plan vs current plan",
        table=seg,
    )
