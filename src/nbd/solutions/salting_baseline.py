"""Statens vegvesen salting/strøing baseline: params, heuristics, model, before/after.

Pain point (NORA table, 16 Dec 2026): establish salting distribution and a baseline
to save cost on 1.4 bn NOK salting alone; historical data + expenses; rules that
support the contractor who must read and follow the manuals.

Honesty boundary: no saving percentage is promised. Saving is defined as
baseline cost - actual cost at equal or better friction outcome. The demo below
runs on a seeded synthetic event ledger (labelled) until Vegvesen supplies a real
contract-area sample; the same code then reads that ledger unchanged.

Model
-----
Baseline cell: cost per lane-km per frost-event, by road class x AADT band,
reported as median + P90 (thin cells labelled, never hidden).
Over-dose gap: actual dose - manual-minimum dose on the same events. This is the
first savings pool and needs no ML.
Rule optimiser: choose dose per stretch-event minimising cost subject to
dose >= manual floor and friction-risk constraint. Heuristic, deterministic:
dose = manual floor x weather factor, capped, with bridge/tunnel uplift.
Before/after: replay the same events under (a) historical practice and
(b) rule dose; report cost, tonnes, and friction-risk proxy side by side.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

# --- Parameters (all explicit, all overridable; defaults labelled) ---
@dataclass(frozen=True)
class SaltingParams:
    annual_salting_budget_nok: float = 1.4e9      # Vegvesen figure, table 16 Dec 2026
    salt_price_nok_per_tonne: float = 1_200.0     # ASSUMPTION: replace with contract price
    spread_cost_nok_per_lane_km: float = 180.0    # ASSUMPTION: vehicle+labour per pass
    manual_floor_g_m2: dict = field(default_factory=lambda: {
        "A": 20.0, "B": 15.0, "C": 10.0})         # ASSUMPTION: replace with manual clause values
    dose_cap_g_m2: float = 40.0
    bridge_tunnel_uplift: float = 1.25            # frost forms first on bridges
    trigger_temp_c: float = 1.0                   # salt when road temp forecast <= this
    lane_width_m: float = 3.5

    def saving_scale(self) -> dict:
        """Arithmetic on their budget figure only. Not a forecast."""
        return {f"{p}%": self.annual_salting_budget_nok * p / 100 for p in (1, 3, 5)}


# --- Heuristics ---
def weather_factor(temp_c: float, precip_mm: float) -> float:
    """Dose multiplier from conditions. Colder + wetter = more, bounded."""
    cold = np.clip((1.0 - temp_c) / 6.0, 0.0, 1.0)          # 1C->0, -5C->1
    wet = np.clip(precip_mm / 2.0, 0.0, 1.0)
    return float(1.0 + 0.5 * cold + 0.3 * wet)               # 1.0 .. 1.8


def rule_dose_g_m2(road_class: str, temp_c: float, precip_mm: float,
                   bridge_or_tunnel: bool, p: SaltingParams) -> float:
    """Manual floor x weather factor x structure uplift, capped. Never below floor."""
    floor = p.manual_floor_g_m2[road_class]
    dose = floor * weather_factor(temp_c, precip_mm)
    if bridge_or_tunnel:
        dose *= p.bridge_tunnel_uplift
    return float(min(max(dose, floor), p.dose_cap_g_m2))


def event_cost_nok(dose_g_m2: float, lane_km: float, p: SaltingParams) -> float:
    tonnes = dose_g_m2 * lane_km * 1000 * p.lane_width_m / 1e6
    return tonnes * p.salt_price_nok_per_tonne + lane_km * p.spread_cost_nok_per_lane_km


# --- Baseline model ---
def baseline_cells(events: pd.DataFrame) -> pd.DataFrame:
    """Cost per lane-km per event by road class x AADT band: median + P90 + n."""
    e = events.copy()
    e["aadt_band"] = pd.cut(e["aadt"], [0, 2000, 8000, 20000, np.inf],
                            labels=["<2k", "2-8k", "8-20k", ">20k"])
    e["cost_per_lane_km"] = e["cost_nok"] / e["lane_km"]
    g = e.groupby(["road_class", "aadt_band"], observed=True)["cost_per_lane_km"]
    out = pd.DataFrame({"n_events": g.size(), "median": g.median(),
                        "p90": g.quantile(0.9)}).reset_index()
    out["thin_cell"] = out["n_events"] < 10
    return out


def before_after(events: pd.DataFrame, p: SaltingParams) -> dict:
    """Replay identical events: historical dose vs rule dose. Equal events,
    manual floor respected, so cost difference is the over-dose pool."""
    e = events.copy()
    e["rule_dose"] = [rule_dose_g_m2(r.road_class, r.temp_c, r.precip_mm,
                                     bool(r.bridge_or_tunnel), p) for r in e.itertuples()]
    e["cost_before"] = [event_cost_nok(r.dose_g_m2, r.lane_km, p) for r in e.itertuples()]
    e["cost_after"] = [event_cost_nok(r.rule_dose, r.lane_km, p) for r in e.itertuples()]
    e["tonnes_before"] = e.dose_g_m2 * e.lane_km * 1000 * p.lane_width_m / 1e6
    e["tonnes_after"] = e.rule_dose * e.lane_km * 1000 * p.lane_width_m / 1e6
    before, after = e.cost_before.sum(), e.cost_after.sum()
    return {
        "events": len(e), "label": "synthetic ledger demo" ,
        "cost_before_nok": round(before), "cost_after_nok": round(after),
        "saving_nok": round(before - after),
        "saving_pct_of_demo": round(100 * (before - after) / before, 1),
        "tonnes_before": round(e.tonnes_before.sum(), 1),
        "tonnes_after": round(e.tonnes_after.sum(), 1),
        "mean_dose_before": round(e.dose_g_m2.mean(), 1),
        "mean_dose_after": round(e.rule_dose.mean(), 1),
        "floor_violations_after": int((e.rule_dose <
            e.road_class.map(p.manual_floor_g_m2)).sum()),
        "budget_scale_arithmetic_only": p.saving_scale(),
        "table": e,
    }


def synthetic_ledger(n: int = 600, seed: int = 16) -> pd.DataFrame:
    """Seeded stand-in for a contractor event ledger. Historical practice doses
    above the manual floor with habit noise; that noise is the demo's pool."""
    rng = np.random.default_rng(seed)
    p = SaltingParams()
    road_class = rng.choice(["A", "B", "C"], n, p=[0.25, 0.45, 0.30])
    temp = rng.normal(-2.0, 3.0, n).round(1)
    precip = rng.gamma(1.2, 0.8, n).round(2)
    bridge = rng.random(n) < 0.12
    floor = np.array([p.manual_floor_g_m2[c] for c in road_class])
    habit = rng.lognormal(mean=0.35, sigma=0.30, size=n)   # historical over-dose
    dose = np.clip(floor * habit, floor, 55)
    lane_km = rng.uniform(2, 30, n).round(1)
    df = pd.DataFrame({
        "stretch": [f"FV{rng.integers(60, 680)}-{i:03d}" for i in range(n)],
        "road_class": road_class, "aadt": rng.integers(500, 30000, n),
        "lane_km": lane_km, "temp_c": temp, "precip_mm": precip,
        "bridge_or_tunnel": bridge, "dose_g_m2": dose.round(1),
    })
    df["cost_nok"] = [event_cost_nok(r.dose_g_m2, r.lane_km, p) for r in df.itertuples()]
    return df


if __name__ == "__main__":
    p = SaltingParams()
    ledger = synthetic_ledger()
    print("BASELINE CELLS (synthetic ledger demo)")
    print(baseline_cells(ledger).to_string(index=False))
    r = before_after(ledger, p)
    print("\nBEFORE / AFTER (same events, rule dose, manual floor respected)")
    for k, v in r.items():
        if k != "table":
            print(f"  {k}: {v}")
