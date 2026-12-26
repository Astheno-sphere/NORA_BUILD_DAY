"""Statens vegvesen: where to spend the next safety krone.

They already have Risikokurve (ML risk per road stretch). The open question after
a risk map is the decision: which measures, where, under this year's budget. That is
an optimisation layer on top of their model, not a replacement for it.

Data: NVDB traffic accidents (type 570) supply accident counts, road cells and speed
limits. NVDB traffic volumes (type 540) supply AADT, joined by road number, stretch
(`Historisk hp` to `Strekning`) and metre interval. Both connectors keep a seeded
synthetic fallback and each input stays labelled live, cache or synthetic. Stretch
length, curvature, tunnel, ice days and measure costs are seeded assumptions.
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


def _traffic_index(vol: pd.DataFrame) -> tuple[dict, dict, dict]:
    """Normalise NVDB 540 traffic rows into road and (road, stretch) interval lookups."""
    required = {"Vegnummer", "Strekning", "Fra meter", "Til meter", "ÅDT, total"}
    if vol is None or len(vol) == 0 or not required.issubset(vol.columns):
        return {}, {}, {}
    years = (pd.to_numeric(vol["År, gjelder for"], errors="coerce")
             if "År, gjelder for" in vol.columns else pd.Series(0, index=vol.index))
    df = pd.DataFrame({
        "_road": pd.to_numeric(vol["Vegnummer"], errors="coerce"),
        "_stretch": pd.to_numeric(vol["Strekning"], errors="coerce"),
        "_from": pd.to_numeric(vol["Fra meter"], errors="coerce"),
        "_to": pd.to_numeric(vol["Til meter"], errors="coerce"),
        "_aadt": pd.to_numeric(vol["ÅDT, total"], errors="coerce"),
        "_year": years.fillna(0),
        "_id": vol["id"].astype(str) if "id" in vol.columns else np.arange(len(vol)).astype(str),
    }).dropna(subset=["_road", "_aadt"])
    df = df[df["_aadt"] > 0]
    if df.empty:
        return {}, {}, {}
    df = (df.sort_values(["_year", "_id"])
          .drop_duplicates(["_road", "_stretch", "_from", "_to"], keep="last"))
    # If a stretch has several survey years, use the latest available year.
    latest = df.groupby(["_road", "_stretch"], dropna=False)["_year"].transform("max")
    df = df[df["_year"] == latest]
    by_road = {int(k): g.reset_index(drop=True) for k, g in df.groupby("_road")}
    by_road_stretch = {
        (int(k[0]), int(k[1])): g.reset_index(drop=True)
        for k, g in df.groupby(["_road", "_stretch"]) if pd.notna(k[1])
    }
    meta = {
        "objects": int(vol["id"].nunique()) if "id" in vol.columns else len(vol),
        "intervals": len(df),
        "year": int(df["_year"].max()) if len(df) else 0,
    }
    return by_road, by_road_stretch, meta


def _interval_aadt(group: pd.DataFrame | None, km: float) -> float:
    if group is None or len(group) == 0 or pd.isna(km):
        return np.nan
    bounded = group["_from"].notna() & group["_to"].notna()
    hit = group[bounded & (group["_from"] <= km) & (km <= group["_to"])]
    if len(hit):
        return float(hit["_aadt"].median())
    # Some 540 objects have a stretch but no interval bounds; use them only when
    # no bounded interval matched.
    free = group[~bounded]
    if len(free):
        return float(free["_aadt"].median())
    return np.nan


def _match_traffic(recent: pd.DataFrame, by_road: dict, by_road_stretch: dict) -> pd.Series:
    def numeric(col: str) -> pd.Series:
        if col not in recent.columns:
            return pd.Series(np.nan, index=recent.index, dtype=float)
        return pd.to_numeric(recent[col], errors="coerce")

    roads, kms, stretches = numeric("Historisk vegnummer"), numeric("Historisk kilometerverdi"), numeric("Historisk hp")
    out: list[float] = []
    for road, km, stretch in zip(roads, kms, stretches):
        val = np.nan
        if pd.notna(road) and pd.notna(km):
            road_i, km_f = int(road), float(km)
            if pd.notna(stretch):
                val = _interval_aadt(by_road_stretch.get((road_i, int(stretch))), km_f)
            if pd.isna(val):
                val = _interval_aadt(by_road.get(road_i), km_f)
        out.append(val)
    return pd.Series(out, index=recent.index, dtype=float)


def _synthetic_aadt(n: int, seed: int) -> np.ndarray:
    """Seeded traffic volume fallback with the same shape as synthetic road_segments."""
    rng = np.random.default_rng(seed + 540)
    return rng.lognormal(8.3, 0.8, n).round().clip(50, None)


def _segments_from_nvdb(acc: pd.DataFrame, vol: pd.DataFrame | None, seed: int) -> tuple[pd.DataFrame | None, dict]:
    """Turn real NVDB accident rows into road cells and join NVDB 540 traffic volumes."""
    if "Ulykkesdato" not in acc.columns or len(acc) < 40:
        return None, {}
    if "id" in acc.columns:
        acc = acc.drop_duplicates("id").copy()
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

    if "Fartsgrense" in recent.columns:
        speed = pd.to_numeric(recent["Fartsgrense"], errors="coerce")
    else:
        speed = pd.Series(np.nan, index=recent.index)
    med_speed = float(speed.median()) if speed.notna().any() else 60.0

    by_road, by_road_stretch, traffic_meta = ({}, {}, {})
    if vol is not None:
        by_road, by_road_stretch, traffic_meta = _traffic_index(vol)
    traffic_aadt = (_match_traffic(recent, by_road, by_road_stretch)
                    if traffic_meta else pd.Series(np.nan, index=recent.index, dtype=float))

    agg = (recent.assign(_speed=speed.fillna(med_speed), _traffic=traffic_aadt)
           .groupby("_seg", sort=True)
           .agg(aadt=("_traffic", "mean"), speed_limit=("_speed", "mean"),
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
        "median_speed": med_speed,
        "traffic_objects": traffic_meta.get("objects", 0),
        "traffic_intervals": traffic_meta.get("intervals", 0),
        "traffic_year": traffic_meta.get("year", 0),
        "matched_cells": int(agg["aadt"].notna().sum()),
    }
    cols = ["segment_id", "aadt", "speed_limit", "length_km", "curvature", "tunnel",
            "ice_days", "accidents_5y", "measure_cost_mnok"]
    return agg[cols], meta


def _eb_shape(observed, expected) -> float:
    """NB2 moments: Var(Y) = mu + mu²/k. Bound near-Poisson fits for finite reporting."""
    excess = float(np.sum((observed - expected) ** 2 - expected))
    mass = float(np.sum(expected ** 2))
    if excess <= 0 or mass <= 0:
        return 1e6
    return min(1e6, mass / excess)


def run(budget_mnok: float = 60.0, measure_effect: float = 0.30, seed: int = 5,
        effect_spread: float = 0.10) -> Result:
    if not np.isfinite(budget_mnok) or budget_mnok < 0:
        raise ValueError("budget_mnok must be finite and nonnegative")
    if not (0 <= measure_effect <= 1 and 0 <= effect_spread <= 1):
        raise ValueError("measure_effect and effect_spread must be fractions in [0, 1]")
    acc, src_acc = live.nvdb_objects("trafikkulykke", NVDB_KOMMUNE, NVDB_LIMIT)
    vol, src_traffic = live.nvdb_objects("trafikkmengde", NVDB_KOMMUNE, NVDB_LIMIT)
    seg, meta = (None, {})
    if src_acc in ("live", "cache"):
        seg, meta = _segments_from_nvdb(acc, vol if src_traffic in ("live", "cache") else None, seed)
    if seg is None:
        seg = syn.road_segments(seed=seed)
        src_acc = "synthetic"
        src_traffic = "synthetic"
        inputs = [
            data_input("accidents", "Road accident records", "synthetic",
                       "seeded synthetic road_segments (NVDB unavailable)", len(seg),
                       "synthetic measures, covariates and costs"),
            data_input("traffic_volume", "Traffic volume (AADT)", "synthetic",
                       "seeded synthetic road_segments (NVDB 540 unavailable)", len(seg)),
            data_input("speed_limit", "Speed limit", "synthetic",
                       "seeded synthetic road_segments", len(seg)),
            data_input("length_km", "Stretch length", "synthetic",
                       "seeded synthetic road_segments", len(seg)),
            data_input("costs", "Measure costs", "synthetic",
                       "seeded uniform 0.5-12 MNOK per measure", len(seg)),
            data_input("covariates", "Road covariates", "synthetic",
                       "speed, length, curvature, tunnel and ice days", len(seg)),
        ]
        real_note = ""
    else:
        matched = int(seg["aadt"].notna().sum())
        if matched:
            fill_aadt = float(seg["aadt"].median())
            seg["aadt"] = seg["aadt"].fillna(fill_aadt)
            traffic_level = src_traffic
            traffic_source = "Statens vegvesen NVDB API v4, traffic volumes (type 540), ÅDT total, Molde"
            traffic_note = (f"matched {matched} of {len(seg)} road/km cells from "
                            f"{meta['traffic_objects']} NVDB 540 objects ({meta['traffic_intervals']} road-stretch intervals, "
                            f"latest year {meta['traffic_year']}); unmatched cells filled with median {fill_aadt:.0f}")
        else:
            seg["aadt"] = _synthetic_aadt(len(seg), seed)
            traffic_level = "synthetic"
            traffic_source = "seeded lognormal synthetic fallback (NVDB 540 unavailable or unmatched)"
            traffic_note = ("NVDB 540 returned no matching road-stretch interval for the accident cells"
                            if src_traffic in ("live", "cache")
                            else "NVDB 540 unavailable; seeded synthetic AADT per road/km cell")
        inputs = [
            data_input("accidents", "Road accident records", src_acc,
                       "Statens vegvesen NVDB API v4, traffic accidents (type 570), Molde", meta["rows"],
                       f"5-year window {meta['from']}..{meta['to']} from a capped {NVDB_LIMIT}-object extract"),
            data_input("traffic_volume", "Traffic volume (AADT)", traffic_level, traffic_source, len(seg),
                       traffic_note),
            data_input("speed_limit", "Speed limit", src_acc, "NVDB 570 accident attribute Fartsgrense", len(seg),
                       f"mean per road/km cell; missing values filled with median {meta['median_speed']:.0f} km/h"),
            data_input("length_km", "Stretch length", "synthetic",
                       "seeded synthetic 0.5-3.0 km per road/km cell; length is not in the extract", len(seg)),
            data_input("costs", "Measure costs", "synthetic",
                       "seeded uniform 0.5-12 MNOK per measure; no measure catalogue connector", len(seg)),
            data_input("covariates", "Curvature, tunnel and ice days", "synthetic",
                       "seeded synthetic covariates for the Poisson model", len(seg)),
        ]
        if matched:
            real_note = (f"NVDB accident extract {meta['from']}..{meta['to']} ({meta['rows']} records) supplies accident counts and speed limits; "
                         f"NVDB 540 traffic volumes supply AADT for {matched} of {len(seg)} road/km cells (latest year {meta['traffic_year']}, "
                         f"unmatched filled with median {fill_aadt:.0f}); stretch length, curvature, ice days and measure costs are seeded assumptions")
        else:
            real_note = (f"NVDB accident extract {meta['from']}..{meta['to']} ({meta['rows']} records) supplies accident counts and speed limits; "
                         "AADT is a seeded synthetic fallback because NVDB 540 traffic volumes did not match; "
                         "stretch length, curvature, ice days and measure costs are seeded assumptions")

    X = np.column_stack([np.log(seg["aadt"]), seg["speed_limit"] / 10, seg["curvature"],
                         seg["tunnel"].astype(int), seg["ice_days"] / 10])
    exposure = seg["length_km"].to_numpy()
    glm = PoissonRegressor(alpha=1e-3, max_iter=1000).fit(X, seg["accidents_5y"] / exposure, sample_weight=exposure)
    expected = glm.predict(X) * exposure

    # Empirical Bayes: shrink the observed count toward the model (regression-to-the-mean fix).
    k = _eb_shape(seg["accidents_5y"].to_numpy(), expected)
    seg["model_expected_5y"] = expected
    w = k / (k + expected)
    seg["eb_risk_5y"] = w * expected + (1 - w) * seg["accidents_5y"]
    seg["benefit"] = seg["eb_risk_5y"] * measure_effect
    cost = seg["measure_cost_mnok"].to_numpy()

    seg["benefit_low"] = seg["eb_risk_5y"] * max(0, measure_effect - effect_spread)
    seg["benefit_high"] = seg["eb_risk_5y"] * min(1, measure_effect + effect_spread)
    seg["benefit_per_mnok"] = seg["benefit"] / cost

    pick = knapsack_select(seg["benefit"].to_numpy(), cost, budget_mnok)
    # Baseline: rank by raw accident count (what a black-spot list does), fill budget greedily.
    order = seg["accidents_5y"].sort_values(ascending=False).index
    base = np.zeros(len(seg), bool); spent = 0.0
    for i in order:
        if spent + cost[i] <= budget_mnok:
            base[i] = True; spent += cost[i]
    seg["selected"] = pick; seg["selected_blackspot"] = base
    assumptions = [f"Each measure cuts risk by {measure_effect:.0%} (replace with crash modification factors per measure type)",
                   f"Low/high use ±{effect_spread:.1%} absolute effectiveness clipped to [0,1] on the fixed portfolio. Scenario bounds only, not confidence intervals.",
                   f"NB2 moment shape {k:.4g} estimated in-sample, capped at 1e6 for Poisson-like fits. No out-of-sample validation.",
                   "One measure per stretch; extend to a measure menu per stretch as a multiple-choice knapsack"]
    if real_note:
        assumptions.insert(0, real_note)
        assumptions.append("NVDB cells are drawn from accident records. Zero-crash stretches outside the extract are absent. Interpret rankings within this sample only.")
    return Result(
        company="Statens vegvesen",
        problem="Turn a risk map into a budget-constrained portfolio of safety measures",
        approach=["Baseline: black-spot list, rank by last 5 years' accident count",
                  "ML: Poisson GLM on traffic, speed, curvature, tunnel, ice days + empirical Bayes shrinkage",
                  "Optimise: 0/1 knapsack MILP, max avoided accidents under the budget"],
        kpis={"budget_mnok": budget_mnok,
              "avoided_accidents_5y_low": float(seg.loc[pick, "benefit_low"].sum()),
              "avoided_accidents_5y_high": float(seg.loc[pick, "benefit_high"].sum()),
              "gain_vs_blackspot_5y": float(seg.loc[pick, "benefit"].sum() - seg.loc[base, "benefit"].sum()),
              "eb_shape": k,
              "budget_remaining_mnok": float(budget_mnok - cost[pick].sum()),
              "avoided_accidents_5y_blackspot": float(seg.loc[base, "benefit"].sum()),
              "avoided_accidents_5y_optimised": float(seg.loc[pick, "benefit"].sum()),
              "segments_funded_blackspot": int(base.sum()), "segments_funded_optimised": int(pick.sum()),
              "budget_used_mnok": float(cost[pick].sum())},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=assumptions,
        pilot="Take Risikokurve output for one county + the measure catalogue with unit costs -> optimised 3-year plan vs current plan",
        table=seg,
    )
