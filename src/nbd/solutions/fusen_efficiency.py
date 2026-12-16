"""FUSen installer efficiency: worker efficiency + wastage reduction.

Table direction (16 Dec 2026): the FUSen pain point is efficiency — worker
efficiency and reduction of wastage in solar installation — not only battery
sizing. This module models that lane with the same honesty rules as the rest
of the engine: params explicit, synthetic demo labelled, saving defined
against a measured baseline, never promised as a percentage.

Model
-----
Baseline cell: crew-hours per kWp installed, by roof type x system size band,
median + P90. Wastage ledger per job: panel/cable/rail offcuts, rework visits,
idle/waiting hours, travel km per kWp, material ordered vs installed.
Heuristics: kit completeness check before dispatch (missing-item = rework),
crew sizing by roof complexity, route clustering of jobs, cut-plan for rails/
cable to minimise offcut, weather window gate (Frost/yr.no) to cut idle days.
Before/after: replay identical jobs under historical practice vs rule plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class EfficiencyParams:
    crew_cost_nok_per_hour: float = 650.0        # ASSUMPTION: loaded installer cost
    material_waste_cost_nok_per_kg: float = 45.0  # ASSUMPTION: blended material value
    rework_visit_cost_nok: float = 4_500.0        # ASSUMPTION: return trip + labour
    travel_cost_nok_per_km: float = 8.0           # ASSUMPTION: van + fuel + time share
    target_hours_per_kwp: dict = field(default_factory=lambda: {
        "flat": 1.1, "pitched": 1.5, "complex": 2.2})  # ASSUMPTION: replace with FUSen norms
    kit_check_rework_cut: float = 0.60            # heuristic: pre-dispatch kit check
    cutplan_waste_cut: float = 0.35               # heuristic: rail/cable cut-plan
    route_cluster_travel_cut: float = 0.20        # heuristic: clustered scheduling
    weather_gate_idle_cut: float = 0.50           # heuristic: forecast-gated dispatch


def baseline_cells(jobs: pd.DataFrame) -> pd.DataFrame:
    j = jobs.copy()
    j["size_band"] = pd.cut(j["kwp"], [0, 10, 50, 200, np.inf],
                            labels=["<10", "10-50", "50-200", ">200"])
    j["hours_per_kwp"] = j["crew_hours"] / j["kwp"]
    g = j.groupby(["roof_type", "size_band"], observed=True)["hours_per_kwp"]
    out = pd.DataFrame({"n_jobs": g.size(), "median_h_per_kwp": g.median(),
                        "p90_h_per_kwp": g.quantile(0.9)}).reset_index()
    out["thin_cell"] = out["n_jobs"] < 10
    return out


def job_cost(row, p: EfficiencyParams) -> float:
    return (row.crew_hours * p.crew_cost_nok_per_hour
            + row.waste_kg * p.material_waste_cost_nok_per_kg
            + row.rework_visits * p.rework_visit_cost_nok
            + row.travel_km * p.travel_cost_nok_per_km
            + row.idle_hours * p.crew_cost_nok_per_hour)


def before_after(jobs: pd.DataFrame, p: EfficiencyParams) -> dict:
    """Same jobs, rule plan applied: kit check, cut-plan, clustering, weather gate,
    crew-hours pulled toward target norm (never below it)."""
    j = jobs.copy()
    j["cost_before"] = [job_cost(r, p) for r in j.itertuples()]
    target = j.roof_type.map(p.target_hours_per_kwp) * j.kwp
    j["crew_hours_after"] = np.maximum(target, j.crew_hours * 0.92)
    j["waste_kg_after"] = j.waste_kg * (1 - p.cutplan_waste_cut)
    j["rework_after"] = j.rework_visits * (1 - p.kit_check_rework_cut)
    j["travel_km_after"] = j.travel_km * (1 - p.route_cluster_travel_cut)
    j["idle_hours_after"] = j.idle_hours * (1 - p.weather_gate_idle_cut)
    after = pd.DataFrame({"crew_hours": j.crew_hours_after, "waste_kg": j.waste_kg_after,
                          "rework_visits": j.rework_after, "travel_km": j.travel_km_after,
                          "idle_hours": j.idle_hours_after})
    j["cost_after"] = [job_cost(r, p) for r in after.itertuples()]
    before, aft = j.cost_before.sum(), j.cost_after.sum()
    return {
        "jobs": len(j), "label": "synthetic job ledger demo",
        "cost_before_nok": round(before), "cost_after_nok": round(aft),
        "saving_nok": round(before - aft),
        "saving_pct_of_demo": round(100 * (before - aft) / before, 1),
        "crew_hours_before": round(j.crew_hours.sum()), "crew_hours_after": round(j.crew_hours_after.sum()),
        "waste_kg_before": round(j.waste_kg.sum()), "waste_kg_after": round(j.waste_kg_after.sum()),
        "rework_before": round(j.rework_visits.sum(), 1), "rework_after": round(j.rework_after.sum(), 1),
        "idle_hours_before": round(j.idle_hours.sum()), "idle_hours_after": round(j.idle_hours_after.sum()),
        "table": j,
    }


def synthetic_jobs(n: int = 300, seed: int = 16) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    p = EfficiencyParams()
    roof = rng.choice(["flat", "pitched", "complex"], n, p=[0.35, 0.45, 0.20])
    kwp = rng.choice([6, 12, 30, 80, 250], n, p=[0.3, 0.3, 0.2, 0.12, 0.08]).astype(float)
    norm = np.array([p.target_hours_per_kwp[r] for r in roof])
    crew_hours = kwp * norm * rng.lognormal(0.22, 0.25, n)   # habit inefficiency
    return pd.DataFrame({
        "job": [f"JOB-{i:03d}" for i in range(n)], "roof_type": roof, "kwp": kwp,
        "crew_hours": crew_hours.round(1),
        "waste_kg": (kwp * rng.uniform(1.5, 5.0, n)).round(1),
        "rework_visits": rng.choice([0, 1, 2], n, p=[0.62, 0.28, 0.10]).astype(float),
        "travel_km": rng.uniform(15, 180, n).round(0),
        "idle_hours": rng.gamma(1.4, 2.2, n).round(1),
    })


if __name__ == "__main__":
    p = EfficiencyParams()
    jobs = synthetic_jobs()
    print("BASELINE CELLS (synthetic job ledger demo)")
    print(baseline_cells(jobs).to_string(index=False))
    r = before_after(jobs, p)
    print("\nBEFORE / AFTER (same jobs, rule plan)")
    for k, v in r.items():
        if k != "table":
            print(f"  {k}: {v}")
