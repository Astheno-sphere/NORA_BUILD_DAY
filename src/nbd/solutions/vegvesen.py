"""Statens vegvesen: where to spend the next safety krone.

They already have Risikokurve (ML risk per road stretch). The open question after
a risk map is the decision: which measures, where, under this year's budget. That is
an optimisation layer on top of their model, not a replacement for it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor

from ..connectors import synthetic as syn
from ..core import Result
from ..engines.optimise import knapsack_select


def run(budget_mnok: float = 60.0, measure_effect: float = 0.30, seed: int = 5) -> Result:
    seg = syn.road_segments(seed=seed)   # swap for NVDB 570 (ulykker) + 540 (trafikkmengde) joined per stretch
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
        data_source="synthetic (NVDB connector ready: nvdb_objects('trafikkulykke'))",
        assumptions=[f"Each measure cuts risk by {measure_effect:.0%} (replace with crash modification factors per measure type)",
                     "One measure per stretch; extend to a measure menu per stretch as a multiple-choice knapsack"],
        pilot="Take Risikokurve output for one county + the measure catalogue with unit costs -> optimised 3-year plan vs current plan",
        table=seg,
    )
