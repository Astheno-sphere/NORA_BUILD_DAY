"""Grieg: voyage speed optimisation for fuel and CO2 (CII / EU ETS exposure).

Fuel per hour rises roughly with speed cubed, so fuel per leg rises with speed squared.
If arrival constraints are on the total voyage, not each leg, re-planning speeds across
legs saves fuel at no schedule cost.
"""

from __future__ import annotations

import pandas as pd

from ..connectors import synthetic as syn
from ..core import Result
from ..engines.optimise import speed_plan

CO2_PER_T_MGO = 3.206    # t CO2 per t marine gas oil (IMO factor)
ETS_EUR_PER_T = 75.0     # placeholder EUA price, update on the day


def run(n_legs: int = 8, slack_h: float = 6.0, seed: int = 7) -> Result:
    legs = syn.voyage_legs(n_legs, seed=seed)
    r = speed_plan(legs["distance_nm"].to_numpy(), legs["window_h"].to_numpy(), total_slack_h=slack_h)
    legs["speed_base_kn"] = r["base_speed_kn"].round(2); legs["speed_opt_kn"] = r["speed_kn"].round(2)
    legs["fuel_base_t"] = r["base_fuel_t"].round(2); legs["fuel_opt_t"] = r["fuel_t"].round(2)
    fb, fo = r["base_fuel_t"].sum(), r["fuel_t"].sum()
    co2_saved = (fb - fo) * CO2_PER_T_MGO
    return Result(
        company="Grieg",
        problem="Cut fuel and CO2 on a voyage by re-planning speed across legs within the schedule",
        approach=["Baseline: each leg sailed exactly on its own time window",
                  "ML (next step): fuel curve learned from noon reports / AIS + weather instead of the cubic law",
                  "Optimise: convex speed LP across legs with a total-time constraint"],
        kpis={"fuel_base_t": fb, "fuel_opt_t": fo, "fuel_saving_pct": (1 - fo / fb) * 100,
              "co2_saved_t": co2_saved, "ets_value_eur": co2_saved * ETS_EUR_PER_T,
              "schedule_slack_used_h": slack_h},
        data_source="synthetic legs (swap in AIS from Kystverket + noon reports)",
        assumptions=["Fuel ~ k d v^2, k tuned for a mid-size vessel", f"{slack_h} h of total schedule slack",
                     f"EUA price {ETS_EUR_PER_T} EUR/t is a placeholder"],
        pilot="Six months of noon reports for 2 vessels -> learned fuel curve + weekly speed plan vs actual",
        table=legs,
    )
