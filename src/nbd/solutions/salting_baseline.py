"""Descriptive winter-maintenance baseline and synthetic arithmetic.

No real treatment recommendations. Synthetic cost comparisons have no measured
friction, verified manual clauses or demonstrated equivalent service outcomes.
They cannot establish avoidable cost or savings. For separate reviewed pilot
measurements, see :mod:`winter_evidence`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from collections.abc import Mapping

import numpy as np
import pandas as pd

from .winter_evidence import require_columns, require_numeric, require_text

# --- Parameters (all explicit, all overridable; defaults labelled) ---
@dataclass(frozen=True)
class SaltingParams:
    annual_salting_budget_nok: float = 1.4e9      # Vegvesen figure, table 16 Dec 2026
    salt_price_nok_per_tonne: float = 1_200.0     # SYNTHETIC price assumption
    spread_cost_nok_per_lane_km: float = 180.0    # SYNTHETIC vehicle+labour assumption
    manual_floor_g_m2: Mapping[str, float] = field(default_factory=lambda: {
        "A": 20.0, "B": 15.0, "C": 10.0})         # SYNTHETIC assumptions, not manual clauses
    dose_cap_g_m2: float = 40.0
    bridge_tunnel_uplift: float = 1.25            # SYNTHETIC multiplier, not a physical rule
    trigger_temp_c: float = 1.0                   # legacy fixture parameter, not used
    lane_width_m: float = 3.5

    def __post_init__(self) -> None:
        """Validate hypothetical arithmetic parameters, not official requirements."""
        nonnegative = (self.annual_salting_budget_nok, self.salt_price_nok_per_tonne,
                       self.spread_cost_nok_per_lane_km, self.dose_cap_g_m2,
                       self.bridge_tunnel_uplift, self.lane_width_m)
        if not np.isfinite(nonnegative).all() or any(v < 0 for v in nonnegative):
            raise ValueError("hypothetical parameters must be finite and nonnegative")
        if self.lane_width_m <= 0 or self.bridge_tunnel_uplift < 1:
            raise ValueError("invalid hypothetical lane width or multiplier")
        if not self.manual_floor_g_m2:
            raise ValueError("hypothetical floors required")
        for cls, floor in self.manual_floor_g_m2.items():
            if not isinstance(cls, str) or not cls.strip() or not np.isfinite(floor):
                raise ValueError("invalid hypothetical floor")
            if floor < 0 or floor > self.dose_cap_g_m2:
                raise ValueError("hypothetical floor exceeds cap or is negative")
        object.__setattr__(self, "manual_floor_g_m2",
                           MappingProxyType(dict(self.manual_floor_g_m2)))

    def saving_scale(self) -> dict:
        """Arithmetic on their budget figure only. Not a forecast."""
        return {f"{p}%": self.annual_salting_budget_nok * p / 100 for p in (1, 3, 5)}


# --- Heuristics ---
def weather_factor(temp_c: float, precip_mm: float) -> float:
    """Illustrative synthetic multiplier, not a physical road model."""
    if not np.isfinite([temp_c, precip_mm]).all() or precip_mm < 0:
        raise ValueError("invalid hypothetical weather values")
    cold = np.clip((1.0 - temp_c) / 6.0, 0.0, 1.0)          # 1C->0, -5C->1
    wet = np.clip(precip_mm / 2.0, 0.0, 1.0)
    return float(1.0 + 0.5 * cold + 0.3 * wet)               # 1.0 .. 1.8


def rule_dose_g_m2(road_class: str, temp_c: float, precip_mm: float,
                   bridge_or_tunnel: bool, p: SaltingParams) -> float:
    """Legacy arithmetic helper for synthetic fixtures only, not a manual rule."""
    if road_class not in p.manual_floor_g_m2:
        raise ValueError("unknown synthetic road class")
    floor = p.manual_floor_g_m2[road_class]
    dose = floor * weather_factor(temp_c, precip_mm)
    if bridge_or_tunnel:
        dose *= p.bridge_tunnel_uplift
    return float(min(max(dose, floor), p.dose_cap_g_m2))


def event_cost_nok(dose_g_m2: float, lane_km: float, p: SaltingParams) -> float:
    if not np.isfinite([dose_g_m2, lane_km]).all() or dose_g_m2 < 0 or lane_km <= 0:
        raise ValueError("invalid hypothetical cost inputs")
    tonnes = dose_g_m2 * lane_km * 1000 * p.lane_width_m / 1e6
    cost = tonnes * p.salt_price_nok_per_tonne + lane_km * p.spread_cost_nok_per_lane_km
    if not np.isfinite(cost):
        raise ValueError("non-finite hypothetical cost")
    return float(cost)


# --- Baseline model ---
def baseline_cells(events: pd.DataFrame) -> pd.DataFrame:
    """Descriptive cost distribution, not a comparison of equivalent service.

    Include event counts, weighted rates and thin cell flags. Require each cost
    to be finite and nonnegative and each exposure positive. Observed ledgers
    should first pass `historical_baseline` with source and event identity.
    """
    columns = ("road_class", "aadt", "cost_nok", "lane_km")
    require_columns(events, columns)
    require_text(events, ("road_class",))
    require_numeric(events, ("aadt", "cost_nok", "lane_km"))
    if (events[["aadt", "cost_nok"]] < 0).any().any() or (events["lane_km"] <= 0).any():
        raise ValueError("negative cost/traffic or nonpositive lane-km")
    e = events.copy()
    for name in ("aadt", "cost_nok", "lane_km"):
        e[name] = e[name].astype(float)  # prevent integer overflow during aggregation
    e["aadt_band"] = pd.cut(e["aadt"], [0, 2000, 8000, 20000, np.inf],
                            labels=["<2k", "2-8k", "8-20k", ">=20k"], right=False)
    e["cost_per_lane_km"] = e["cost_nok"] / e["lane_km"]
    if not np.isfinite(e["cost_per_lane_km"]).all():
        raise ValueError("non-finite rate")
    grouped = e.groupby(["road_class", "aadt_band"], observed=True)
    rates = grouped["cost_per_lane_km"]
    out = pd.DataFrame({"n_events": rates.size(), "median": rates.median(),
                        "p90": rates.quantile(0.9), "total_cost_nok": grouped["cost_nok"].sum(),
                        "total_lane_km": grouped["lane_km"].sum()}).reset_index()
    out["weighted_cost_per_lane_km"] = out["total_cost_nok"] / out["total_lane_km"]
    if not np.isfinite(out[["median", "p90", "total_cost_nok", "total_lane_km",
                             "weighted_cost_per_lane_km"]].to_numpy()).all():
        raise ValueError("non-finite aggregate")
    out["thin_cell"] = out["n_events"] < 10
    return out


def historical_baseline(events: pd.DataFrame, *, source_ref: str) -> pd.DataFrame:
    """Summarize source-supplied observed costs only; no counterfactual inference.

    Source reference must identify the contract ledger snapshot. This schema
    checks record identity and numeric integrity, not source authenticity.
    """
    if not isinstance(source_ref, str) or not source_ref.strip():
        raise ValueError("source ledger reference required")
    require_columns(events, ("event_id",))
    require_text(events, ("event_id",))
    if not events["event_id"].is_unique:
        raise ValueError("duplicate event_id")
    if events.attrs.get("data_origin") in ("synthetic", "simulation"):
        raise ValueError("synthetic or simulated ledger cannot enter observed historical baseline")
    out = baseline_cells(events)
    out["source_ref"] = source_ref
    out["evidence_status"] = "observed_costs_as_supplied_not_independently_verified"
    return out


def before_after(events: pd.DataFrame, p: SaltingParams) -> dict:
    """Synthetic-only arithmetic comparison. Never computes actual saving.

    Equal scenarios and assumed floors cannot demonstrate equal friction,
    regulatory compliance or safety. Real ledgers must use historical_baseline
    and, if available, independently reviewed paired observed study evidence.
    """
    if not isinstance(events, pd.DataFrame) or events.attrs.get("data_origin") != "synthetic":
        raise ValueError("synthetic replay only; use historical_baseline for observed ledgers")
    baseline_cells(events)
    require_columns(events, ("road_class", "temp_c", "precip_mm", "bridge_or_tunnel",
                             "dose_g_m2", "lane_km"))
    require_numeric(events, ("temp_c", "precip_mm", "dose_g_m2", "lane_km"))
    if (events[["precip_mm", "dose_g_m2"]] < 0).any().any():
        raise ValueError("negative hypothetical treatment/weather input")
    if not events["bridge_or_tunnel"].map(lambda x: isinstance(x, (bool, np.bool_))).all():
        raise ValueError("bridge_or_tunnel must contain booleans")
    e = events.copy()
    e["rule_dose"] = [rule_dose_g_m2(r.road_class, r.temp_c, r.precip_mm,
                                     bool(r.bridge_or_tunnel), p) for r in e.itertuples()]
    e["cost_before"] = [event_cost_nok(r.dose_g_m2, r.lane_km, p) for r in e.itertuples()]
    e["cost_after"] = [event_cost_nok(r.rule_dose, r.lane_km, p) for r in e.itertuples()]
    e["tonnes_before"] = e.dose_g_m2 * e.lane_km * 1000 * p.lane_width_m / 1e6
    e["tonnes_after"] = e.rule_dose * e.lane_km * 1000 * p.lane_width_m / 1e6
    before, after = float(e.cost_before.sum()), float(e.cost_after.sum())
    if not np.isfinite([before, after]).all():
        raise ValueError("non-finite hypothetical cost")
    return {
        "events": len(e), "label": "synthetic ledger demo",
        "status": "abstain", "operational_use_allowed": False,
        "reason": "hypothetical arithmetic only; no measured friction or approved rules",
        "evidence_origin": "synthetic",
        "cost_before_nok": round(before), "cost_after_nok": round(after),
        "hypothetical_cost_difference_nok": round(before - after),
        "hypothetical_cost_difference_pct": round(100 * (before - after) / before, 1) if before else None,
        "saving_nok": None, "saving_pct_of_demo": None,
        "tonnes_before": round(e.tonnes_before.sum(), 1),
        "tonnes_after": round(e.tonnes_after.sum(), 1),
        "mean_dose_before": round(e.dose_g_m2.mean(), 1),
        "mean_dose_after": round(e.rule_dose.mean(), 1),
        "assumed_floor_violations_after": int((e.rule_dose <
            e.road_class.map(p.manual_floor_g_m2)).sum()),
        "budget_scale_arithmetic_only": p.saving_scale(),
        "table": e,
    }


def synthetic_ledger(n: int = 600, seed: int = 16) -> pd.DataFrame:
    """Seeded synthetic stand-in, not a contractor event ledger."""
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0:
        raise ValueError("positive integer number of fixture events required")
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
    df.attrs["data_origin"] = "synthetic"
    return df


if __name__ == "__main__":
    p = SaltingParams()
    ledger = synthetic_ledger()
    print("BASELINE CELLS (synthetic ledger demo)")
    print(baseline_cells(ledger).to_string(index=False))
    r = before_after(ledger, p)
    print("\nHYPOTHETICAL COST SCENARIOS (not observed; no operational saving established)")
    for k, v in r.items():
        if k != "table":
            print(f"  {k}: {v}")
