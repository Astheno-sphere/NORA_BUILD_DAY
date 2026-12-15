"""Statens vegvesen: winter maintenance (brøyting and strøing) routes.

Plough districts are usually fixed by habit: one truck, one area. A capacitated VRP over the same
roads, with a shift-length limit and road priority, shows how many km and how much time to
'all priority roads cleared' a re-plan can save. Road graph is synthetic around Molde; the NVDB
connector and offsim's OSM road layer are the hooks for the real one.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..connectors import live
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
    sectors = (seg["angle"] / (2 * np.pi) * n_trucks).astype(int).clip(0, n_trucks - 1).to_numpy()
    routes = []
    for k in range(n_trucks):
        todo = [i + 1 for i in np.flatnonzero(sectors == k)]
        r, here = [], 0
        while todo:
            j = min(todo, key=lambda x: D[here, x]); r.append(j); todo.remove(j); here = j
        routes.append(r)
    return routes


def run(n_segments: int = 45, n_trucks: int = 5, shift_km: float = 260.0, speed_kmh: float = 35.0,
        seed: int = 21, fast: bool = False, use_osm: bool = False,
        osm_graph_path: str = "out/osm/molde/graph.parquet",
        osm_manifest_path: str = "out/osm/molde/manifest.json") -> Result:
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
        if seg is None:
            raise ValueError(f"OSM graph has no road edges: {graph_path}")
        inputs = [
            data_input("osm_graph", "OSM road graph", osm_manifest.get("data_level", "cache"),
                       f"OpenStreetMap graph {graph_path}", len(graph.edges),
                       f"graph sha256 {osm_manifest.get('graph_hash')}; snapshot {osm_manifest.get('source_timestamp_osm_base')}"),
            data_input("geometry", "Road segment locations", "cache",
                       "OSM graph edge midpoints", len(seg)),
            data_input("lengths", "Segment lengths", "cache",
                       "OSM edge length in metres", len(seg)),
            data_input("priority", "Road priority", "synthetic",
                       "highway class mapping: trunk/primary A, secondary/tertiary B, rest C", len(seg)),
        ]
        geo_note = (f"Locations and lengths are {len(seg)} OSM graph edges near Molde; "
                    f"priority is a highway-class scenario mapping")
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
                           f"{len(seg)} of {pool} points within 70 km of the Molde depot, spread by distance"),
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
    work = service  # km of ploughing per node, used as 'demand' against the shift length
    routes, info = solve_cvrp(Ds, work, capacity=shift_km, n_vehicles=n_trucks, max_route=shift_km, time_limit_s=main_limit_s)
    base = _sector_baseline(seg, Ds, n_trucks)

    # Priority plan: A roads first (own VRP), then the rest (second VRP), truck k does both in order.
    is_a = np.r_[False, (seg["priority"] == "A").to_numpy()]
    a_nodes = np.flatnonzero(is_a); rest_nodes = np.flatnonzero(~is_a)[1:]
    def sub_vrp(nodes, cap):
        idx = np.r_[0, nodes]
        rs, _ = solve_cvrp(Ds[np.ix_(idx, idx)], work[idx], capacity=cap, n_vehicles=n_trucks, max_route=cap, time_limit_s=sub_limit_s)
        return [[int(idx[j]) for j in r] for r in rs]
    ra = sub_vrp(a_nodes, shift_km * 0.40)
    rr = sub_vrp(rest_nodes, shift_km * 0.60)
    prio = [a + b for a, b in zip(ra, rr)]

    def stats(rs):
        lengths = [route_length(r, Ds) for r in rs]
        # time until every A road is done: position of the last A segment along each route
        a_done = []
        for r in rs:
            cum, here, last_a = 0.0, 0, 0.0
            for j in r:
                cum += Ds[here, j]; here = j
                if seg.iloc[j - 1]["priority"] == "A":
                    last_a = cum
            a_done.append(last_a)
        return sum(lengths), max(lengths), max(a_done) / speed_kmh

    tb, mb, ab = stats(base)
    to, mo, ao = stats(routes)
    tp, mp, ap = stats(prio)
    prio_unserved = len(seg) - sum(len(r) for r in prio)
    seg["truck_optimised"] = -1; seg["truck_baseline"] = -1
    for k, r in enumerate(routes):
        seg.loc[[j - 1 for j in r], "truck_optimised"] = k
    for k, r in enumerate(base):
        seg.loc[[j - 1 for j in r], "truck_baseline"] = k
    return Result(
        company="Statens vegvesen (winter)",
        problem="Re-plan plough and salting routes: fewer km, priority roads cleared sooner",
        approach=["Baseline: fixed districts by compass sector, nearest-neighbour inside each",
                  "Predict (next): snowfall and road-surface temperature per stretch from met.no + road weather stations",
                  f"Optimise: capacitated VRP ({info['solver']}) with shift length, segment service km and depot"],
        kpis={"total_km_baseline": tb, "total_km_optimised": to, "km_saved_pct": (1 - to / tb) * 100,
              "longest_shift_km_baseline": mb, "longest_shift_km_optimised": mo,
              "hours_to_clear_A_roads_baseline": ab, "hours_to_clear_A_roads_optimised": ao,
              "total_km_priority_plan": tp, "hours_to_clear_A_roads_priority_plan": ap,
              "longest_shift_km_priority_plan": mp, "segments_unserved_priority_plan": float(prio_unserved),
              "segments_unserved": float(len(info["unserved"]))},
        data_source=input_label(inputs), data_inputs=inputs,
        assumptions=[geo_note,
                     "Straight-line km x 1.3 detour; real run uses the road graph (offsim roads layer / NVDB)",
                     f"{n_trucks} trucks, {shift_km} km shift, {speed_kmh} km/h ploughing",
                     "Min-km plan ignores priority and can clear A roads later than today; the priority plan "
                     "(A roads VRP first, then the rest) is the trade-off to discuss: km vs time-to-A"]
                    + ([f"OSM graph sha256 {osm_manifest.get('graph_hash')} · snapshot {osm_manifest.get('source_timestamp_osm_base')}",
                        "OSM priority is a highway-class scenario mapping, not a signed road priority list",
                        "VRP uses straight-line distance between edge midpoints; it is not turn-by-turn routing"]
                       if use_osm else []),
        pilot="One contract area (driftskontrakt): road list, priorities, depot and truck data -> plan vs this winter's GPS logs",
        table=seg.drop(columns=["angle"]),
    )
