"""Directed OSM road graph, A* routing and transient state simulation.

Every edge keeps its OSM way id, geometry, length, maxspeed value and maxspeed
source. Lengths use haversine metres on EPSG:4326 lon/lat. No geometry is
synthesised here: each route leg follows stored edge geometry.
"""

from __future__ import annotations

import hashlib
import heapq
import json
import math
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

GRAPH_SCHEMA_VERSION = "osm-twin.graph/1.0"
OSM_ATTRIBUTION = "© OpenStreetMap contributors"
OSM_LICENCE = "ODbL 1.0"

ROAD_CLASSES = frozenset(
    {
        "motorway",
        "trunk",
        "primary",
        "secondary",
        "tertiary",
        "unclassified",
        "residential",
        "service",
        "living_street",
        "motorway_link",
        "trunk_link",
        "primary_link",
        "secondary_link",
        "tertiary_link",
        "road",
    }
)

# Scenario defaults. These are model assumptions, not legal speed limits.
DEFAULT_SPEED_KMH = {
    "motorway": 90.0,
    "motorway_link": 60.0,
    "trunk": 80.0,
    "trunk_link": 55.0,
    "primary": 70.0,
    "primary_link": 50.0,
    "secondary": 60.0,
    "secondary_link": 45.0,
    "tertiary": 50.0,
    "tertiary_link": 35.0,
    "unclassified": 50.0,
    "residential": 30.0,
    "living_street": 15.0,
    "service": 20.0,
    "road": 40.0,
    "ferry": 27.6,
}

MAXSPEED_SOURCES = ("osm_tag", "class_default", "osm_duration")


class NoRouteError(RuntimeError):
    """Raised when no path exists between two graph nodes."""


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance in metres between two (lon, lat) points."""
    lon1, lat1 = a
    lon2, lat2 = b
    r = 6_371_008.8
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(h)))


def polyline_length_m(coords: Iterable[tuple[float, float]]) -> float:
    pts = list(coords)
    return sum(haversine_m(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def parse_maxspeed(tags: dict[str, Any], highway: str) -> tuple[float, str]:
    """Return (km/h, source). Tagged values win over class defaults."""
    raw = str(tags.get("maxspeed", "")).strip().lower()
    if raw:
        if raw in ("walk", "walking"):
            return 5.0, "osm_tag"
        m = re.search(r"(\d+(?:\.\d+)?)", raw)
        if m:
            value = float(m.group(1))
            if "mph" in raw:
                value *= 1.609344
            if value > 0:
                return value, "osm_tag"
    default = DEFAULT_SPEED_KMH.get(highway, DEFAULT_SPEED_KMH["road"])
    return float(default), "class_default"


def parse_duration_s(raw: str | None) -> float | None:
    """Parse OSM duration text such as '00:35' or '35 min' to seconds."""
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if not text:
        return None
    m = re.fullmatch(r"(\d+):(\d{1,2})(?::(\d{1,2}))?", text)
    if m:
        a, b, c = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
        # OSM ferry duration is HH:MM, with optional HH:MM:SS.
        return float(a * 3600 + b * 60 + c) if m.group(3) is not None else float(a * 3600 + b * 60)
    m = re.search(r"(\d+(?:\.\d+)?)\s*(h|hour|hours|min|mins|minute|minutes|s|sec|seconds)?", text)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2) or "min"
    if unit.startswith("h"):
        return value * 3600.0
    if unit.startswith("s"):
        return value
    return value * 60.0


def parse_interval_s(raw: str | None) -> float | None:
    """Parse OSM ferry interval text such as '30' or 'at_least:180' (minutes)."""
    if raw is None:
        return None
    text = str(raw).strip().lower()
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", text)
    if not m:
        return None
    value = float(m.group(1))
    if value <= 0:
        return None
    return value * 60.0


def _round_coords(coords: Iterable[Iterable[float]], places: int = 7) -> tuple[tuple[float, float], ...]:
    return tuple((round(float(p[0]), places), round(float(p[1]), places)) for p in coords)


def _oneway_value(tags: dict[str, Any], highway: str) -> str:
    raw = str(tags.get("oneway", "")).strip().lower()
    if raw in ("yes", "true", "1"):
        return "yes"
    if raw in ("-1", "reverse"):
        return "-1"
    if raw in ("no", "false", "0"):
        return "no"
    if tags.get("junction") == "roundabout" or highway == "motorway":
        return "yes"
    return "no"


@dataclass(frozen=True)
class Edge:
    edge_id: str
    way_id: int
    from_node: int
    to_node: int
    highway: str
    name: str
    ref: str
    oneway: str
    ferry: bool
    length_m: float
    maxspeed_kmh: float
    maxspeed_source: str
    freeflow_s: float
    headway_s: float | None
    geometry: tuple[tuple[float, float], ...]
    surface: str = ""

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["geometry_json"] = json.dumps(
            [[round(lon, 7), round(lat, 7)] for lon, lat in self.geometry],
            separators=(",", ":"),
        )
        row.pop("geometry", None)
        return row

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "Edge":
        geom = row.get("geometry")
        if geom is None:
            geom = json.loads(row.get("geometry_json") or "[]")
        coords = _round_coords(geom)
        return cls(
            edge_id=str(row["edge_id"]),
            way_id=int(row["way_id"]),
            from_node=int(row["from_node"]),
            to_node=int(row["to_node"]),
            highway=str(row.get("highway") or "road"),
            name=str(row.get("name") or ""),
            ref=str(row.get("ref") or ""),
            oneway=str(row.get("oneway") or "no"),
            ferry=_as_bool(row.get("ferry")),
            length_m=float(row["length_m"]),
            maxspeed_kmh=float(row["maxspeed_kmh"]),
            maxspeed_source=str(row.get("maxspeed_source") or "class_default"),
            freeflow_s=float(row["freeflow_s"]),
            headway_s=None if row.get("headway_s") is None or _is_nan(row.get("headway_s")) else float(row["headway_s"]),
            geometry=coords,
            surface=str(row.get("surface") or ""),
        )


def _as_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes")
    if _is_nan(value):
        return False
    return bool(value)


def _is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)


class RoadGraph:
    """Directed graph built from stored edge rows. Order stabilised by edge id."""

    def __init__(self, edges: Iterable[Edge], manifest: dict[str, Any] | None = None) -> None:
        self.manifest = dict(manifest or {})
        self.edges: list[Edge] = sorted(edges, key=lambda e: e.edge_id)
        self.edge_by_id: dict[str, Edge] = {e.edge_id: e for e in self.edges}
        self.nodes: dict[int, tuple[float, float]] = {}
        self.adj: dict[int, list[tuple[Edge, int]]] = {}
        for edge in self.edges:
            if len(edge.geometry) < 2:
                raise ValueError(f"edge {edge.edge_id} has fewer than two points")
            self.nodes.setdefault(edge.from_node, edge.geometry[0])
            self.nodes.setdefault(edge.to_node, edge.geometry[-1])
            # Keep sink nodes (incoming only, for example a oneway dead end)
            # addressable as route destinations.
            self.adj.setdefault(edge.from_node, [])
            self.adj.setdefault(edge.to_node, [])
            if edge.oneway != "-1":
                self.adj[edge.from_node].append((edge, 1))
            if edge.oneway != "yes":
                self.adj[edge.to_node].append((edge, -1))
        for node in self.adj:
            self.adj[node].sort(key=lambda item: (item[0].edge_id, item[1]))

    def to_frame(self) -> pd.DataFrame:
        rows = [e.to_row() for e in self.edges]
        columns = [
            "edge_id",
            "way_id",
            "from_node",
            "to_node",
            "highway",
            "name",
            "ref",
            "oneway",
            "ferry",
            "length_m",
            "maxspeed_kmh",
            "maxspeed_source",
            "freeflow_s",
            "headway_s",
            "geometry_json",
            "surface",
        ]
        return pd.DataFrame(rows, columns=columns).sort_values("edge_id").reset_index(drop=True)

    def write_parquet(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self.to_frame().to_parquet(target, index=False)
        return target

    @classmethod
    def from_parquet(cls, path: str | Path, manifest: dict[str, Any] | None = None) -> "RoadGraph":
        df = pd.read_parquet(path)
        records = df.to_dict(orient="records")
        return cls([Edge.from_row(r) for r in records], manifest=manifest)

    def graph_hash(self) -> str:
        records = []
        for edge in self.edges:
            records.append(
                {
                    "edge_id": edge.edge_id,
                    "way_id": edge.way_id,
                    "from_node": edge.from_node,
                    "to_node": edge.to_node,
                    "highway": edge.highway,
                    "name": edge.name,
                    "ref": edge.ref,
                    "oneway": edge.oneway,
                    "ferry": edge.ferry,
                    "length_m": round(edge.length_m, 3),
                    "maxspeed_kmh": round(edge.maxspeed_kmh, 3),
                    "maxspeed_source": edge.maxspeed_source,
                    "freeflow_s": round(edge.freeflow_s, 2),
                    "headway_s": None if edge.headway_s is None else round(edge.headway_s, 1),
                    "geometry": [[round(x, 7), round(y, 7)] for x, y in edge.geometry],
                }
            )
        payload = {"schema": GRAPH_SCHEMA_VERSION, "edges": records}
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(blob).hexdigest()

    def nearest_node(self, lon: float, lat: float) -> int:
        if not self.nodes:
            raise NoRouteError("graph has no nodes")
        target = (float(lon), float(lat))
        best_node = None
        best_dist = float("inf")
        for node in sorted(self.nodes):
            d = haversine_m(target, self.nodes[node])
            if d < best_dist:
                best_dist = d
                best_node = node
        if best_node is None:
            raise NoRouteError("graph has no routable nodes")
        return best_node

    def resolve_node(self, spec: Any) -> int:
        if isinstance(spec, int):
            if spec not in self.nodes:
                raise NoRouteError(f"node {spec} is not in graph")
            return spec
        if isinstance(spec, (tuple, list)) and len(spec) == 2:
            # (lon, lat)
            return self.nearest_node(float(spec[0]), float(spec[1]))
        raise TypeError("node spec must be an int or (lon, lat)")

    def _edge_cost_s(self, edge: Edge, speed_factor: float) -> float:
        if edge.ferry:
            return edge.freeflow_s
        return edge.freeflow_s / speed_factor

    def _edge_speed_kmh(self, edge: Edge, speed_factor: float) -> float:
        if edge.ferry:
            return edge.maxspeed_kmh
        return edge.maxspeed_kmh * speed_factor

    def shortest_path(
        self,
        start_node: int,
        end_node: int,
        *,
        speed_factor: float = 1.0,
        closed_edges: Iterable[str] | None = None,
        avoid_ferries: bool = False,
    ) -> list[tuple[Edge, int]]:
        if speed_factor <= 0:
            raise ValueError("speed_factor must be positive")
        if start_node not in self.nodes or end_node not in self.nodes:
            raise NoRouteError("start or end node is not in graph")
        closed = set(closed_edges or ())
        max_speed = max(
            (
                self._edge_speed_kmh(e, speed_factor)
                for e in self.edges
                if not (avoid_ferries and e.ferry) and e.edge_id not in closed
            ),
            default=0.0,
        )
        if max_speed <= 0:
            raise NoRouteError("no usable edges in graph")
        target_pt = self.nodes[end_node]
        h_scale = max_speed / 3.6

        def heuristic(node: int) -> float:
            return haversine_m(self.nodes[node], target_pt) / h_scale

        g_score = {start_node: 0.0}
        came_from: dict[int, tuple[int, Edge, int]] = {}
        heap: list[tuple[float, float, int]] = [(heuristic(start_node), 0.0, start_node)]
        closed_set: set[int] = set()
        while heap:
            _, g, node = heapq.heappop(heap)
            if node in closed_set:
                continue
            closed_set.add(node)
            if node == end_node:
                steps: list[tuple[Edge, int]] = []
                cur = end_node
                while cur != start_node:
                    prev, edge, direction = came_from[cur]
                    steps.append((edge, direction))
                    cur = prev
                steps.reverse()
                return steps
            for edge, direction in self.adj.get(node, ()):  # type: ignore[arg-type]
                if edge.edge_id in closed:
                    continue
                if avoid_ferries and edge.ferry:
                    continue
                nxt = edge.to_node if direction == 1 else edge.from_node
                if nxt in closed_set:
                    continue
                ng = g + self._edge_cost_s(edge, speed_factor)
                if ng < g_score.get(nxt, float("inf")) - 1e-9:
                    g_score[nxt] = ng
                    came_from[nxt] = (node, edge, direction)
                    heapq.heappush(heap, (ng + heuristic(nxt), ng, nxt))
        raise NoRouteError(f"no route from node {start_node} to node {end_node}")

    def route(
        self,
        start: Any,
        end: Any,
        *,
        speed_factor: float = 1.0,
        closed_edges: Iterable[str] | None = None,
        avoid_ferries: bool = False,
        ferry_wait_s: float | None = None,
        start_label: str = "",
        end_label: str = "",
    ) -> dict[str, Any]:
        """Route between node ids or (lon, lat) points along stored edge geometry."""
        start_node = self.resolve_node(start)
        end_node = self.resolve_node(end)
        steps = self.shortest_path(
            start_node,
            end_node,
            speed_factor=speed_factor,
            closed_edges=closed_edges,
            avoid_ferries=avoid_ferries,
        )
        segments: list[dict[str, Any]] = []
        full_geom: list[list[float]] = []
        prev_ferry = False
        total_distance = 0.0
        road_m = 0.0
        ferry_m = 0.0
        drive_s = 0.0
        ferry_s = 0.0
        ferry_wait = 0.0
        for edge, direction in steps:
            coords = list(edge.geometry)
            if direction == -1:
                coords.reverse()
            travel_s = self._edge_cost_s(edge, speed_factor)
            speed_kmh = self._edge_speed_kmh(edge, speed_factor)
            wait_before = 0.0
            if edge.ferry and not prev_ferry:
                if ferry_wait_s is not None:
                    wait_before = max(0.0, float(ferry_wait_s))
                elif edge.headway_s is not None:
                    wait_before = edge.headway_s / 2.0
                ferry_wait += wait_before
            segment = {
                "edge_id": edge.edge_id,
                "way_id": edge.way_id,
                "name": edge.name,
                "phase": "ferry" if edge.ferry else "road",
                "highway": "ferry" if edge.ferry else edge.highway,
                "length_m": edge.length_m,
                "speed_kmh": speed_kmh,
                "travel_s": travel_s,
                "wait_before_s": wait_before,
                "maxspeed_source": edge.maxspeed_source,
                "coords": [[lon, lat] for lon, lat in coords],
            }
            segments.append(segment)
            for pt in segment["coords"]:
                if not full_geom or full_geom[-1] != pt:
                    full_geom.append(pt)
            total_distance += edge.length_m
            if edge.ferry:
                ferry_m += edge.length_m
                ferry_s += travel_s
            else:
                road_m += edge.length_m
                drive_s += travel_s
            prev_ferry = edge.ferry
        if ferry_wait_s is not None:
            wait_policy = "explicit ferry_wait_s"
        elif ferry_wait > 0:
            wait_policy = "OSM interval / 2 (expected wait assumption)"
        else:
            wait_policy = "no ferry wait applied"
        return {
            "from": {
                "node": start_node,
                "lon": self.nodes[start_node][0],
                "lat": self.nodes[start_node][1],
                "label": start_label,
            },
            "to": {
                "node": end_node,
                "lon": self.nodes[end_node][0],
                "lat": self.nodes[end_node][1],
                "label": end_label,
            },
            "path": [start_node] + [
                edge.to_node if direction == 1 else edge.from_node for edge, direction in steps
            ],
            "edges": [
                {
                    "edge_id": s["edge_id"],
                    "way_id": s["way_id"],
                    "name": s["name"],
                    "phase": s["phase"],
                    "highway": s["highway"],
                    "length_m": s["length_m"],
                    "speed_kmh": s["speed_kmh"],
                    "travel_s": s["travel_s"],
                    "wait_before_s": s["wait_before_s"],
                    "maxspeed_source": s["maxspeed_source"],
                }
                for s in segments
            ],
            "segments": segments,
            "geometry": full_geom,
            "distance_m": total_distance,
            "road_m": road_m,
            "ferry_m": ferry_m,
            "drive_s": drive_s,
            "ferry_s": ferry_s,
            "duration_s": drive_s + ferry_s,
            "ferry_wait_s": ferry_wait,
            "total_s": drive_s + ferry_s + ferry_wait,
            "wait_policy": wait_policy,
            "speed_factor": float(speed_factor),
            "closed_edges": sorted(set(closed_edges or ())),
            "avoid_ferries": bool(avoid_ferries),
            "model_label": "scenario estimate from cached OSM graph, not a measured trip",
        }


def interpolate_polyline(coords: list[list[float]] | tuple[tuple[float, float], ...], fraction: float) -> tuple[float, float]:
    """Interpolate a (lon, lat) point at a fraction of polyline length."""
    pts = [(float(p[0]), float(p[1])) for p in coords]
    if not pts:
        raise ValueError("empty polyline")
    if len(pts) == 1:
        return pts[0]
    frac = min(1.0, max(0.0, float(fraction)))
    lengths = [haversine_m(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(lengths)
    if total <= 0:
        return pts[0]
    target = frac * total
    acc = 0.0
    for i, seg_len in enumerate(lengths):
        if target <= acc + seg_len or i == len(lengths) - 1:
            local = 0.0 if seg_len <= 0 else (target - acc) / seg_len
            local = min(1.0, max(0.0, local))
            return (
                pts[i][0] + (pts[i + 1][0] - pts[i][0]) * local,
                pts[i][1] + (pts[i + 1][1] - pts[i][1]) * local,
            )
        acc += seg_len
    return pts[-1]


def simulate_route(
    route: dict[str, Any],
    departure: str | datetime = "2026-12-16T08:00:00+01:00",
    *,
    dt_s: float = 30.0,
    wait_override_s: float | None = None,
) -> pd.DataFrame:
    """Build time-indexed vehicle states along a routed path.

    State rows are deterministic for a given route, departure and time step.
    Ferry waiting is a scenario assumption derived from OSM headway, not a
    timetable lookup.
    """
    if dt_s <= 0:
        raise ValueError("dt_s must be positive")
    if isinstance(departure, str):
        dep = datetime.fromisoformat(departure.replace("Z", "+00:00"))
    else:
        dep = departure
    if dep.tzinfo is None:
        dep = dep.replace(tzinfo=timezone.utc)

    segments = route.get("segments") or []
    if not segments:
        raise ValueError("route has no segments")
    stages: list[dict[str, Any]] = []
    first_ferry_wait_seen = False
    for seg in segments:
        wait_before = float(seg.get("wait_before_s") or 0.0)
        if wait_override_s is not None and seg["phase"] == "ferry":
            if not first_ferry_wait_seen:
                wait_before = max(0.0, float(wait_override_s))
                first_ferry_wait_seen = True
            else:
                wait_before = 0.0
        if wait_before > 0:
            p0 = seg["coords"][0]
            stages.append(
                {
                    "edge_id": seg["edge_id"],
                    "phase": "ferry_wait",
                    "travel_s": wait_before,
                    "speed_kmh": 0.0,
                    "length_m": 0.0,
                    "coords": [p0, p0],
                }
            )
        stages.append(
            {
                "edge_id": seg["edge_id"],
                "phase": seg["phase"],
                "travel_s": float(seg["travel_s"]),
                "speed_kmh": float(seg["speed_kmh"]),
                "length_m": float(seg["length_m"]),
                "coords": seg["coords"],
            }
        )
    total_s = sum(s["travel_s"] for s in stages)
    starts: list[float] = []
    acc = 0.0
    for stage in stages:
        starts.append(acc)
        acc += stage["travel_s"]
    stage_idx = 0
    rows: list[dict[str, Any]] = []
    elapsed_values = []
    t = 0.0
    while t < total_s - 1e-9:
        elapsed_values.append(t)
        t += dt_s
    elapsed_values.append(total_s)
    cumulative_progress = 0.0
    for elapsed in elapsed_values:
        while stage_idx < len(stages) - 1 and elapsed >= starts[stage_idx] + stages[stage_idx]["travel_s"] - 1e-9:
            cumulative_progress += stages[stage_idx]["length_m"]
            stage_idx += 1
        stage = stages[stage_idx]
        start = starts[stage_idx]
        travel = stage["travel_s"]
        frac = 0.0 if travel <= 0 else min(1.0, max(0.0, (elapsed - start) / travel))
        lon, lat = interpolate_polyline(stage["coords"], frac)
        progress_m = cumulative_progress + frac * float(stage["length_m"])
        rows.append(
            {
                "elapsed_s": round(float(elapsed), 3),
                "timestamp": (dep + timedelta(seconds=float(elapsed))).isoformat(timespec="seconds"),
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "edge_id": stage["edge_id"],
                "phase": stage["phase"],
                "speed_kmh": round(float(stage["speed_kmh"]), 2),
                "progress_m": round(progress_m, 1),
                "progress_frac": round(
                    progress_m / float(route["distance_m"]) if route.get("distance_m") else 0.0, 5
                ),
                "stage_fraction": round(frac, 5),
                "is_final": elapsed >= total_s - 1e-9,
            }
        )
    return pd.DataFrame(rows)
