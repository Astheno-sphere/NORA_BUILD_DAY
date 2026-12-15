"""Grieg: voyage speed optimisation for fuel and CO2 (CII / EU ETS exposure).

Fuel per hour rises roughly with speed cubed, so fuel per leg rises with speed squared.
If arrival constraints are on the total voyage, not each leg, re-planning speeds across
legs saves fuel at no schedule cost.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..connectors import live, synthetic as syn
from ..core import Result
from ..engines.optimise import speed_plan
from ..provenance import data_input, input_label

CO2_PER_T_MGO = 3.206    # t CO2 per t marine gas oil (IMO factor)
ETS_EUR_PER_T = 75.0     # placeholder EUA price, update on the day


def _ais_speed() -> tuple[float | None, int, str]:
    """Median moving speed (knots) from cargo-vessel AIS fixes, when live or cached AIS exists."""
    ais, src = live.barentswatch_ais()
    if src not in ("live", "cache") or ais.empty or "sog" not in ais.columns:
        return None, 0, "synthetic"
    sog = pd.to_numeric(ais["sog"], errors="coerce")
    mask = sog.between(5.0, 25.0)
    if "ship_type" in ais.columns:
        st = pd.to_numeric(ais["ship_type"], errors="coerce")
        cargo = mask & st.between(70, 79)
        if int(cargo.sum()) >= 20:
            mask = cargo
    sub = ais[mask]
    if len(sub) < 10:
        return None, 0, "synthetic"
    speed = float(np.clip(pd.to_numeric(sub["sog"], errors="coerce").median(), 10.0, 15.0))
    return speed, len(sub), src


def run(n_legs: int = 8, slack_h: float = 6.0, seed: int = 7) -> Result:
    legs = syn.voyage_legs(n_legs, seed=seed)
    ais_speed, ais_rows, src_ais = _ais_speed()
    if ais_speed is not None:
        legs["window_h"] = (legs["distance_nm"] / ais_speed).round(1)
    r = speed_plan(legs["distance_nm"].to_numpy(), legs["window_h"].to_numpy(), total_slack_h=slack_h)
    legs["speed_base_kn"] = r["base_speed_kn"].round(2); legs["speed_opt_kn"] = r["speed_kn"].round(2)
    legs["fuel_base_t"] = r["base_fuel_t"].round(2); legs["fuel_opt_t"] = r["fuel_t"].round(2)
    fb, fo = r["base_fuel_t"].sum(), r["fuel_t"].sum()
    co2_saved = (fb - fo) * CO2_PER_T_MGO
    inputs = [
        data_input("legs", "Voyage legs", "synthetic", "seeded synthetic distances between Norwegian ports and Rotterdam", len(legs),
                   "distances and port sequence are not from a voyage-plan connector"),
        data_input("ais_speed", "Observed vessel speed", src_ais if ais_speed is not None else "synthetic",
                   "BarentsWatch AIS latest positions (median SOG of moving cargo vessels)" if ais_speed is not None
                   else "BarentsWatch AIS needs keys or a cache; fallback uses seeded 11-14 kn baseline windows",
                   ais_rows, (f"median {ais_speed:.1f} kn set baseline leg windows" if ais_speed is not None
                              else "baseline leg windows are synthetic")),
        data_input("fuel_curve", "Fuel curve", "synthetic", "cubic fuel law k d v^2 tuned for a mid-size vessel", 0,
                   "noon reports are not connected"),
    ]
    ais_assumption = (f"Baseline leg windows use observed AIS median speed {ais_speed:.1f} kn ({src_ais}); distances remain synthetic"
                      if ais_speed is not None else "AIS speeds unavailable; baseline leg windows use seeded synthetic speeds")
    return Result(
        company="Grieg",
        problem="Cut fuel and CO2 on a voyage by re-planning speed across legs within the schedule",
        approach=["Baseline: each leg sailed exactly on its own time window",
                  "ML (next step): fuel curve learned from noon reports / AIS + weather instead of the cubic law",
                  "Optimise: convex speed LP across legs with a total-time constraint"],
        kpis={"fuel_base_t": fb, "fuel_opt_t": fo, "fuel_saving_pct": (1 - fo / fb) * 100,
              "co2_saved_t": co2_saved, "ets_value_eur": co2_saved * ETS_EUR_PER_T,
              "schedule_slack_used_h": slack_h},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[ais_assumption,
                     "Fuel ~ k d v^2, k tuned for a mid-size vessel", f"{slack_h} h of total schedule slack",
                     f"EUA price {ETS_EUR_PER_T} EUR/t is a placeholder"],
        pilot="Six months of noon reports for 2 vessels -> learned fuel curve + weekly speed plan vs actual",
        table=legs,
    )
