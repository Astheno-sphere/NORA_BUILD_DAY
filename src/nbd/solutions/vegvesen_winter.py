"""Illustrative Statens vegvesen winter-maintenance routing.

Compare only independently audited full-coverage plans under the same shift
constraints. The geometry and service model are illustrative; no field
clearance guarantee or operational approval is produced.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from dataclasses import dataclass
from numbers import Integral

import numpy as np
import pandas as pd

from ..connectors import live
from ..engines.winter import salt_budget, route_timeline
from ..core import Result
from ..engines.routing import distance_matrix, route_length, solve_cvrp
from ..osm.graph import RoadGraph, interpolate_polyline
from ..provenance import data_input, input_label

DEPOT = (7.16, 62.737)   # Molde area (lon, lat), illustrative


def _segments(n: int, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    ang = rng.uniform(0, 2 * np.pi, n)
    r_km = rng.gamma(2.2, 7.0, n).clip(2, 45)
    lon = DEPOT[0] + r_km * np.cos(ang) / (111.32 * np.cos(np.radians(DEPOT[1])))
    lat = DEPOT[1] + r_km * np.sin(ang) / 110.57
    return pd.DataFrame({
        "segment": [f"FV{rng.integers(60, 680)}-{i:02d}" for i in range(n)],
        "lon": lon, "lat": lat, "length_km": rng.uniform(1.5, 9.0, n).round(1),
        "priority": rng.choice(["A", "B", "C"], n, p=[0.25, 0.45, 0.30]),   # A = high AADT / bus route
        "angle": ang,
    })


def _segments_from_points(pts: pd.DataFrame, n: int, seed: int, max_km: float = 70.0) -> tuple[pd.DataFrame | None, int]:
    """Pick n real Trafikkdata points spread by distance around the Molde depot."""
    if not {"id", "name", "lat", "lon"}.issubset(pts.columns) or len(pts) < max(20, n):
        return None, 0
    # A duplicated provider ID is not a second service segment.
    pts = pts.copy()
    pts["lat"] = pd.to_numeric(pts["lat"], errors="coerce")
    pts["lon"] = pd.to_numeric(pts["lon"], errors="coerce")
    pts = pts.loc[pts["id"].notna() & pts["lat"].between(-90.0, 90.0)
                  & pts["lon"].between(-180.0, 180.0)]
    pts["id"] = pts["id"].astype(str)
    pts = pts.loc[pts["id"].str.strip().ne("")].drop_duplicates("id", keep=False)
    if len(pts) < max(20, n):
        return None, 0
    lat0, lon0 = DEPOT[1], DEPOT[0]
    dist = np.hypot((pts["lat"] - lat0) * 111.0,
                    (pts["lon"] - lon0) * 111.32 * np.cos(np.radians(lat0)))
    cand = pts.assign(_km=dist).loc[dist <= max_km].sort_values(["_km", "id"]).reset_index(drop=True)
    if len(cand) < max(20, n):
        cand = pts.assign(_km=dist).sort_values(["_km", "id"]).head(max(n, 45)).reset_index(drop=True)
    if len(cand) < n:
        return None, 0
    pool = len(cand)
    if len(cand) > n:
        idx = np.unique(np.linspace(0, len(cand) - 1, n).round().astype(int))
        cand = cand.iloc[idx].reset_index(drop=True)
    rng = np.random.default_rng(seed)
    lon, lat = cand["lon"].to_numpy(float), cand["lat"].to_numpy(float)
    angle = np.arctan2(lat - lat0, (lon - lon0) * np.cos(np.radians(lat0)))
    seg = pd.DataFrame({
        "segment": cand["id"].astype(str).to_numpy(),
        "name": cand["name"].astype(str).to_numpy(),
        "lon": lon, "lat": lat,
        "length_km": rng.uniform(1.5, 9.0, len(cand)).round(1),
        "priority": rng.choice(["A", "B", "C"], len(cand), p=[0.25, 0.45, 0.30]),
        "angle": angle,
    })
    return seg, pool


def _segments_from_osm(graph: RoadGraph, n: int, seed: int) -> pd.DataFrame | None:
    """Pick n OSM road edges spread by distance around the Molde depot."""
    edges = [e for e in graph.edges if not e.ferry and e.length_m >= 50.0]
    if not edges:
        return None
    lat0, lon0 = DEPOT[1], DEPOT[0]
    rows = []
    for edge in edges:
        lon, lat = interpolate_polyline(edge.geometry, 0.5)
        dist = float(np.hypot((lat - lat0) * 111.0,
                              (lon - lon0) * 111.32 * np.cos(np.radians(lat0))))
        rows.append((dist, edge, float(lon), float(lat)))
    rows.sort(key=lambda item: (item[0], item[1].edge_id))
    if len(rows) > n:
        idx = np.unique(np.linspace(0, len(rows) - 1, n).round().astype(int))
        rows = [rows[i] for i in idx]
    priority = {
        "motorway": "A", "trunk": "A", "primary": "A",
        "secondary": "B", "tertiary": "B",
    }
    out = []
    for _, edge, lon, lat in rows:
        out.append({
            "segment": edge.edge_id,
            "name": edge.name or edge.ref or edge.highway,
            "lon": lon,
            "lat": lat,
            "length_km": round(edge.length_m / 1000.0, 3),
            "priority": priority.get(edge.highway, "C"),
            "angle": float(np.arctan2(lat - lat0, (lon - lon0) * np.cos(np.radians(lat0)))),
        })
    return pd.DataFrame(out)


def _sector_baseline(seg: pd.DataFrame, D: np.ndarray, n_trucks: int) -> list[list[int]]:
    """Fixed districts: split the compass into equal sectors, nearest-neighbour inside each."""
    sectors = ((seg["angle"] % (2 * np.pi)) / (2 * np.pi) * n_trucks).astype(int).clip(0, n_trucks - 1).to_numpy()
    routes = []
    for k in range(n_trucks):
        todo = [i + 1 for i in np.flatnonzero(sectors == k)]
        r, here = [], 0
        while todo:
            j = min(todo, key=lambda x: D[here, x]); r.append(j); todo.remove(j); here = j
        routes.append(r)
    return routes


@dataclass(frozen=True)
class RouteAudit:
    """Audit the actual assignment rather than trusting the solver's KPI totals."""

    missing: tuple[int, ...]
    duplicates: tuple[int, ...]
    invalid_nodes: int
    count_matches: bool
    lengths: tuple[float, ...]
    shift_violations: int
    reported_consistent: bool

    @property
    def complete(self) -> bool:
        return (self.count_matches and not self.missing and not self.duplicates
                and self.invalid_nodes == 0)

    @property
    def feasible(self) -> bool:
        return self.complete and self.shift_violations == 0 and self.reported_consistent


_NO_REPORT = object()


def _audit_routes(routes, D: np.ndarray, n_segments: int, n_trucks: int, shift_km: float,
                  *, reported_unserved=_NO_REPORT) -> RouteAudit:
    """Check each expected node is visited once, by valid in-shift vehicle routes.

    Solver-provided unserved metadata, when supplied, must agree with actual
    route coverage. Evaluate distance using the original floating-point cost
    matrix rather than rounded solver distances.
    """
    if D.shape != (n_segments + 1, n_segments + 1) or not np.isfinite(D).all() or (D < 0).any():
        raise ValueError("invalid route distance matrix")
    if not np.isfinite(shift_km) or shift_km <= 0:
        raise ValueError("shift_km must be finite and positive")
    valid_node = lambda j: isinstance(j, Integral) and not isinstance(j, (bool, np.bool_)) and 1 <= j <= n_segments
    expected = set(range(1, n_segments + 1))
    assigned: Counter[int] = Counter()
    lengths = []
    invalid = 0
    count_matches = isinstance(routes, (tuple, list)) and len(routes) == n_trucks
    for route in routes if isinstance(routes, (tuple, list)) else ():
        if not isinstance(route, (list, tuple)):
            invalid += 1
            continue
        nodes = []
        for j in route:
            if valid_node(j):
                nodes.append(int(j))
            else:
                invalid += 1
        assigned.update(nodes)
        if len(nodes) == len(route):
            lengths.append(route_length(nodes, D))
    missing = tuple(sorted(expected - assigned.keys()))
    duplicates = tuple(sorted(j for j, count in assigned.items() if count > 1))
    consistent = reported_unserved is _NO_REPORT or (
        isinstance(reported_unserved, (tuple, list))
        and all(valid_node(j) for j in reported_unserved)
        and sorted(reported_unserved) == list(missing)
    )
    violations = sum(not np.isfinite(length) or length > shift_km + 1e-6 for length in lengths)
    return RouteAudit(missing, duplicates, invalid, count_matches,
                      tuple(lengths), violations, bool(consistent))


def _audit_reason(audit: RouteAudit) -> str:
    return (f"missing={len(audit.missing)}, duplicates={len(audit.duplicates)}, "
            f"invalid={audit.invalid_nodes}, shift violations={audit.shift_violations}, "
            f"vehicle count matches={audit.count_matches}, "
            f"solver report consistent={audit.reported_consistent}")


def _clearance_hours(routes, seg: pd.DataFrame, D: np.ndarray, speed_kmh: float) -> float:
    """Evaluate only after complete, feasible assignment has been independently checked."""
    times = []
    for route in routes:
        cumulative, here, last_a = 0.0, 0, 0.0
        for j in route:
            cumulative += D[here, j]
            here = j
            if seg.iloc[j - 1]["priority"] == "A":
                last_a = cumulative
        times.append(last_a)
    return float(max(times, default=0.0) / speed_kmh)



def run(n_segments: int = 45, n_trucks: int = 5, shift_km: float = 260.0, speed_kmh: float = 35.0,
        seed: int = 21, fast: bool = False, use_osm: bool = False,
        osm_graph_path: str = "out/osm/molde/graph.parquet",
        osm_manifest_path: str = "out/osm/molde/manifest.json",
        dose_g_m2: float = 10.0, residual_g_m2: float = 0.0, loss_fraction: float = 0.2,
        width_m: float = 3.5, hopper_kg: float = 5000.0) -> Result:
    if (not isinstance(n_segments, Integral) or isinstance(n_segments, (bool, np.bool_)) or n_segments <= 0
            or not isinstance(n_trucks, Integral) or isinstance(n_trucks, (bool, np.bool_)) or n_trucks <= 0):
        raise ValueError("positive integer n_segments and n_trucks required")
    if not np.isfinite([shift_km, speed_kmh]).all() or shift_km <= 0 or speed_kmh <= 0:
        raise ValueError("positive finite shift_km and speed_kmh required")
    if not np.isfinite(hopper_kg) or hopper_kg <= 0:
        raise ValueError("hopper_kg must be finite and positive")
    # fast=True shortens solver limits for sensitivity previews; the demo default is unchanged.
    main_limit_s, sub_limit_s = (1, 1) if fast else (8, 5)
    osm_manifest: dict = {}
    if use_osm:
        graph_path = Path(osm_graph_path)
        manifest_path = Path(osm_manifest_path)
        if not graph_path.is_file():
            raise FileNotFoundError(f"OSM graph not found: {graph_path}; run 'nbd osm slice' first")
        if manifest_path.is_file():
            osm_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        graph = RoadGraph.from_parquet(graph_path, manifest=osm_manifest)
        seg = _segments_from_osm(graph, n_segments, seed)
        if seg is None or len(seg) != n_segments:
            raise ValueError(f"OSM graph has insufficient road edges: {graph_path}")
        inputs = [
            data_input("osm_graph", "OSM road graph", osm_manifest.get("data_level", "cache"),
                       f"OpenStreetMap graph {graph_path}", len(graph.edges),
                       f"graph sha256 {osm_manifest.get('graph_hash')}; snapshot {osm_manifest.get('source_timestamp_osm_base')}"),
            data_input("geometry", "Road segment locations", "cache", "OSM graph edge midpoints", len(seg)),
            data_input("lengths", "Segment lengths", "cache", "OSM edge length in metres", len(seg)),
            data_input("priority", "Road priority", "synthetic",
                       "highway class mapping: trunk/primary A, secondary/tertiary B, rest C", len(seg)),
        ]
        geo_note = (f"Locations and lengths are {len(seg)} OSM graph edges near Molde; "
                    "priority is a highway-class scenario mapping; travel between segments is still straight-line x1.3, not graph routing")
    else:
        pts, src_pts = live.traffic_points(15)
        seg, pool = (None, 0)
        if src_pts in ("live", "cache"):
            seg, pool = _segments_from_points(pts, n_segments, seed)
        if seg is None:
            seg = _segments(n_segments, seed)
            src_pts = "synthetic"
            inputs = [
                data_input("geometry", "Road segment locations", "synthetic",
                           "seeded random points around the Molde depot", n_segments),
                data_input("lengths", "Segment lengths", "synthetic", "seeded 1.5-9.0 km per segment", n_segments),
                data_input("priority", "Road priority", "synthetic", "seeded A/B/C class per segment", n_segments),
            ]
            geo_note = "Road geometry, lengths and priority are synthetic around Molde"
        else:
            inputs = [
                data_input("geometry", "Traffic point locations", src_pts,
                           "Statens vegvesen Trafikkdata GraphQL traffic registration points, county 15", len(seg),
                           f"{len(seg)} of {pool} points selected by distance from Molde (70 km search, broader fallback)"),
                data_input("lengths", "Segment lengths", "synthetic",
                           "seeded 1.5-9.0 km per traffic point; length is not in Trafikkdata", len(seg)),
                data_input("priority", "Road priority", "synthetic",
                           "seeded A/B/C class; traffic volumes are not joined per point", len(seg)),
            ]
            geo_note = f"Locations are {len(seg)} Trafikkdata traffic points near Molde ({src_pts}); lengths and priority are synthetic"
    lon = np.r_[DEPOT[0], seg["lon"].to_numpy()]
    lat = np.r_[DEPOT[1], seg["lat"].to_numpy()]
    D = distance_matrix(lon, lat)
    # Service = ploughing the segment itself, both directions; add it to every arc entering the node.
    service = np.r_[0.0, 2 * seg["length_km"].to_numpy()]
    Ds = D + service[None, :]
    if len(seg) != n_segments or not np.isfinite(Ds).all() or (Ds < 0).any():
        raise ValueError("invalid segment geometry or service model")
    masses = salt_budget(service[1:], width_m, dose_g_m2, residual_g_m2, loss_fraction)
    for name, values in masses.items():
        seg[name] = values
    work = service  # km of ploughing per node, used as 'demand' against the shift length
    routes, info = solve_cvrp(Ds, work, capacity=shift_km, n_vehicles=n_trucks, max_route=shift_km, time_limit_s=main_limit_s)
    base = _sector_baseline(seg, Ds, n_trucks)

    # Priority plan: A roads first (own VRP), then the rest (second VRP), truck k does both in order.
    is_a = np.r_[False, (seg["priority"] == "A").to_numpy()]
    a_nodes = np.flatnonzero(is_a); rest_nodes = np.flatnonzero(~is_a)[1:]
    def sub_vrp(nodes, cap):
        idx = np.r_[0, nodes]
        local_D = Ds[np.ix_(idx, idx)]
        if len(nodes) == 0:
            rs, sub_info = [[] for _ in range(n_trucks)], {"unserved": []}
        else:
            rs, sub_info = solve_cvrp(local_D, work[idx], capacity=cap,
                                     n_vehicles=n_trucks, max_route=cap,
                                     time_limit_s=sub_limit_s)
        audit = _audit_routes(rs, local_D, len(nodes), n_trucks, cap,
                              reported_unserved=sub_info.get("unserved"))
        if audit.invalid_nodes or not audit.count_matches:
            return [[] for _ in range(n_trucks)], audit
        return [[int(idx[j]) for j in r] for r in rs], audit

    ra, audit_a = sub_vrp(a_nodes, shift_km * 0.40)
    rr, audit_r = sub_vrp(rest_nodes, shift_km * 0.60)
    prio = [a + b for a, b in zip(ra, rr)]
    baseline = _audit_routes(base, Ds, n_segments, n_trucks, shift_km)
    optimized = _audit_routes(routes, Ds, n_segments, n_trucks, shift_km,
                              reported_unserved=info.get("unserved"))
    priority = _audit_routes(prio, Ds, n_segments, n_trucks, shift_km)
    priority_ok = priority.feasible and audit_a.feasible and audit_r.feasible

    kpis = {
        "baseline_feasible": float(baseline.feasible),
        "optimised_feasible": float(optimized.feasible),
        "priority_plan_feasible": float(priority_ok),
        "segments_unserved_baseline": float(len(baseline.missing)),
        "segments_unserved": float(len(optimized.missing)),
        "segments_unserved_priority_plan": float(len(priority.missing)),
        "duplicate_assignments_optimised": float(len(optimized.duplicates)),
        "duplicate_assignments_priority_plan": float(len(priority.duplicates)),
        "shift_violations_baseline": float(baseline.shift_violations),
        "shift_violations_optimised": float(optimized.shift_violations),
        "shift_violations_priority_plan": float(priority.shift_violations),
    }
    kpis.update({name: float(values.sum()) for name, values in masses.items()})
    # Distance of a full-coverage but over-shift sector baseline is descriptive
    # only. No savings or clearance claim when comparison is not equivalent.
    if baseline.complete and all(np.isfinite(baseline.lengths)):
        kpis.update(total_km_baseline=sum(baseline.lengths),
                    longest_shift_km_baseline=max(baseline.lengths))
    if baseline.feasible and len(a_nodes):
        kpis["hours_to_clear_A_roads_baseline"] = _clearance_hours(base, seg, Ds, speed_kmh)
    if optimized.feasible:
        kpis.update(total_km_optimised=sum(optimized.lengths),
                    longest_shift_km_optimised=max(optimized.lengths))
        if len(a_nodes):
            kpis["hours_to_clear_A_roads_optimised"] = _clearance_hours(routes, seg, Ds, speed_kmh)
    if baseline.feasible and optimized.feasible and kpis["total_km_baseline"] > 0:
        kpis["km_saved_pct"] = (1 - kpis["total_km_optimised"] / kpis["total_km_baseline"]) * 100
    if priority_ok:
        kpis.update(total_km_priority_plan=sum(priority.lengths),
                    longest_shift_km_priority_plan=max(priority.lengths))
        if len(a_nodes):
            kpis["hours_to_clear_A_roads_priority_plan"] = _clearance_hours(prio, seg, Ds, speed_kmh)

    assumptions = [geo_note,
                   f"Full-network salt scenario, independent of dispatch: {width_m:g} m per pass, "
                   f"{dose_g_m2:g} g/m² added to {residual_g_m2:g} g/m² residual, "
                   f"{loss_fraction:.1%} combined loss over one event. No calibrated weather or friction model.",
                   f"Routing checks distance only. Separate payload check assumes {hopper_kg:g} kg per truck, "
                   "no reloads. Timelines use one speed and exclude reload delays.",
                   "Straight-line km x 1.3 detour; a real run needs a verified road graph",
                   f"{n_trucks} trucks, {shift_km} km shift, {speed_kmh} km/h ploughing",
                   "Modelled travel and service distance only; not a measured saving or road clearance guarantee",
                   "Priority model: each truck serves its assigned A roads first; no fleet-wide A-before-other-roads guarantee",
                   "Baseline audit: " + _audit_reason(baseline),
                   "Optimised audit: " + _audit_reason(optimized),
                   "Priority audit: " + _audit_reason(priority),
                   "Priority phase A audit: " + _audit_reason(audit_a),
                   "Priority phase remaining audit: " + _audit_reason(audit_r)]
    if not baseline.feasible or not optimized.feasible:
        assumptions.append("ABSTAIN from distance-saving comparison: both plans must cover every segment once and respect the shift")
    if not priority_ok:
        assumptions.append("ABSTAIN from priority-plan distance and clearance claims: incomplete or infeasible priority assignment")
    if not len(a_nodes):
        assumptions.append("No A roads in the scenario: A-road clearance time not applicable")

    seg["truck_optimised"] = -1
    seg["truck_baseline"] = -1
    # Do not export an infeasible candidate assignment as an executable plan.
    if optimized.feasible:
        timeline, fleet = route_timeline(routes, D, service, masses["salt_applied_kg"], speed_kmh, hopper_kg)
        for name, values in timeline.items():
            seg[name] = values
        kpis.update(fleet)
        if fleet["trucks_over_capacity"]:
            assumptions.append("ABSTAIN from single-load salting: hopper capacity exceeded. "
                               "The distance plan and timing are illustrative only.")
        for k, r in enumerate(routes):
            seg.loc[[j - 1 for j in r], "truck_optimised"] = k
    if baseline.feasible:
        for k, r in enumerate(base):
            seg.loc[[j - 1 for j in r], "truck_baseline"] = k
    return Result(
        company="Statens vegvesen (winter)",
        problem="Compare winter routes, service times, salt mass balance and single-load payload limits",
        approach=["Baseline: fixed districts by compass sector, nearest-neighbour inside each",
                  "Predict (next): snowfall and road-surface temperature per stretch from met.no + road weather stations",
                  f"Optimise: capacitated VRP ({info.get('solver', 'unknown')}) with shift length, segment service km and depot"],
        kpis=kpis,
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=assumptions,
        pilot="One contract area (driftskontrakt): road list, priorities, depot and truck data -> plan vs this winter's GPS logs",
        table=seg.drop(columns=["angle"]),
    )
