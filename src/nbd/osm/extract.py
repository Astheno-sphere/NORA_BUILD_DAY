"""Extract a routable OSM graph, lakes, coastline and places from Overpass JSON.

The first slice uses a dated Overpass extract for Molde. The raw JSON, query,
bbox, source timestamp and SHA256 are stored with the graph manifest. No
geometry is invented: roads and ferries keep OSM coordinates, and the ferry
crossing keeps OSM duration and headway tags.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .graph import (
    GRAPH_SCHEMA_VERSION,
    OSM_ATTRIBUTION,
    OSM_LICENCE,
    ROAD_CLASSES,
    DEFAULT_SPEED_KMH,
    Edge,
    RoadGraph,
    haversine_m,
    parse_duration_s,
    parse_interval_s,
    parse_maxspeed,
    polyline_length_m,
)

OVERPASS_ENDPOINT = "https://overpass.openstreetmap.fr/api/interpreter"
# (min_lon, min_lat, max_lon, max_lat)
FETCH_BBOX = (6.93, 62.61, 7.38, 62.82)
GRAPH_BBOX = FETCH_BBOX
VIEW_BBOX = (6.95, 62.635, 7.36, 62.778)
# Context layers need a margin around the routing extract.
CONTEXT_BBOX = (6.88, 62.58, 7.50, 62.87)
USER_AGENT = "nbd-osm-slice/0.1 (NORA Build Day; offline cache)"


def overpass_query(bbox: tuple[float, float, float, float] = FETCH_BBOX) -> str:
    w, s, e, n = bbox
    cw, cs, ce, cn = CONTEXT_BBOX
    return f"""[out:json][timeout:60];
(
  way["highway"]({s},{w},{n},{e});
  way["route"="ferry"]({cs},{cw},{cn},{ce});
  way["natural"="coastline"]({cs},{cw},{cn},{ce});
  way["natural"="water"]({s},{w},{n},{e});
  relation["natural"="water"]({s},{w},{n},{e});
  relation["natural"="bay"]({s},{w},{n},{e});
  relation["waterway"="riverbank"]({s},{w},{n},{e});
  way["natural"="bay"]({s},{w},{n},{e});
  node["place"]({cs},{cw},{cn},{ce});
);
out geom;"""


def fetch_overpass(
    raw_path: str | Path,
    meta_path: str | Path,
    *,
    bbox: tuple[float, float, float, float] = FETCH_BBOX,
    endpoint: str = OVERPASS_ENDPOINT,
    timeout_s: float = 90.0,
    force: bool = False,
) -> tuple[Path, Path]:
    """Fetch and cache the canonical Molde Overpass response with provenance."""
    raw = Path(raw_path)
    meta_file = Path(meta_path)
    if raw.exists() and meta_file.exists() and not force:
        return raw, meta_file
    query = overpass_query(bbox)
    req = urllib.request.Request(
        endpoint,
        data=query.encode("utf-8"),
        headers={"User-Agent": USER_AGENT, "Content-Type": "text/plain;charset=UTF-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as response:
        payload = response.read()
    parsed = json.loads(payload)
    meta = {
        "endpoint": endpoint,
        "source_url": endpoint,
        "query": query,
        "bbox_wgs84": list(bbox),
        "requested_at_unix": int(time.time()),
        "fetched_date": time.strftime("%Y-%m-%d", time.gmtime()),
        "timestamp_osm_base": parsed.get("osm3s", {}).get("timestamp_osm_base"),
        "bytes": len(payload),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "licence": OSM_LICENCE,
        "attribution": OSM_ATTRIBUTION,
        "data_level": "live",
    }
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(payload)
    meta_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return raw, meta_file


def load_raw(raw_path: str | Path, meta_path: str | Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    raw = Path(raw_path)
    payload = raw.read_bytes()
    parsed = json.loads(payload)
    meta_file = Path(meta_path) if meta_path else raw.with_name(raw.stem + "_meta.json")
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    else:
        meta = {
            "endpoint": "cached Overpass JSON",
            "source_url": "cached Overpass JSON",
            "timestamp_osm_base": parsed.get("osm3s", {}).get("timestamp_osm_base"),
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "licence": OSM_LICENCE,
            "attribution": OSM_ATTRIBUTION,
        }
    meta.setdefault("sha256", hashlib.sha256(payload).hexdigest())
    meta.setdefault("bytes", len(payload))
    meta["data_level"] = "cache"
    return parsed, meta


def _way_coords(element: dict[str, Any]) -> list[tuple[float, float]]:
    return [(float(p["lon"]), float(p["lat"])) for p in element.get("geometry", [])]


def _bbox_intersects(coords: list[tuple[float, float]], bbox: tuple[float, float, float, float]) -> bool:
    if not coords:
        return False
    w, s, e, n = bbox
    xs = [p[0] for p in coords]
    ys = [p[1] for p in coords]
    return not (max(xs) < w or min(xs) > e or max(ys) < s or min(ys) > n)


def _point_in_bbox(lon: float, lat: float, bbox: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    w, s, e, n = bbox
    return (w - pad) <= lon <= (e + pad) and (s - pad) <= lat <= (n + pad)


def _is_motor_ferry(tags: dict[str, Any], coords: list[tuple[float, float]], bbox: tuple[float, float, float, float]) -> bool:
    if tags.get("route") != "ferry":
        return False
    if str(tags.get("motorcar", "")).lower() == "no" or str(tags.get("motor_vehicle", "")).lower() == "no":
        return False
    if str(tags.get("motorcar", "")).lower() not in ("yes", "true", "1") and str(
        tags.get("motor_vehicle", "")
    ).lower() not in ("yes", "true", "1"):
        return False
    if len(coords) < 2:
        return False
    # Keep the two car ferries that start and end inside the study extract.
    return _point_in_bbox(coords[0][0], coords[0][1], bbox, 0.01) and _point_in_bbox(
        coords[-1][0], coords[-1][1], bbox, 0.01
    )


def _oneway(tags: dict[str, Any], highway: str, ferry: bool) -> str:
    raw = str(tags.get("oneway", "")).strip().lower()
    if raw in ("yes", "true", "1"):
        return "yes"
    if raw in ("-1", "reverse"):
        return "-1"
    if raw in ("no", "false", "0"):
        return "no"
    if ferry:
        return "no"
    if tags.get("junction") == "roundabout" or highway == "motorway":
        return "yes"
    return "no"


def _stitch_rings(lines: list[list[tuple[float, float]]], tol: float = 1e-5) -> list[list[tuple[float, float]]]:
    """Join tagged multipolygon member ways into closed rings."""
    remaining = []
    for line in lines:
        pts = [(round(x, 7), round(y, 7)) for x, y in line]
        if len(pts) >= 2:
            remaining.append(pts)
    rings: list[list[tuple[float, float]]] = []

    def same(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol

    while remaining:
        ring = remaining.pop(0)
        guard = 0
        while not same(ring[0], ring[-1]) and remaining and guard < len(remaining) + 5:
            guard += 1
            joined = False
            for i, line in enumerate(remaining):
                if same(ring[-1], line[0]):
                    ring.extend(line[1:])
                    remaining.pop(i)
                    joined = True
                    break
                if same(ring[-1], line[-1]):
                    ring.extend(list(reversed(line))[1:])
                    remaining.pop(i)
                    joined = True
                    break
                if same(ring[0], line[-1]):
                    ring = line[:-1] + ring
                    remaining.pop(i)
                    joined = True
                    break
                if same(ring[0], line[0]):
                    ring = list(reversed(line))[:-1] + ring
                    remaining.pop(i)
                    joined = True
                    break
            if not joined:
                break
        if len(ring) >= 4 and same(ring[0], ring[-1]):
            rings.append(ring)
    return rings


def _water_polygons(elements: list[dict[str, Any]], view_bbox: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    polygons: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add_polygon(pid: str, tags: dict[str, Any], rings: list[list[tuple[float, float]]]) -> None:
        if pid in seen:
            return
        clean_rings: list[list[list[float]]] = []
        for ring in rings:
            if len(ring) < 4:
                continue
            pts = [[round(float(x), 7), round(float(y), 7)] for x, y in ring]
            if pts[0] != pts[-1]:
                pts.append(pts[0])
            if _bbox_intersects([(p[0], p[1]) for p in pts], view_bbox):
                clean_rings.append(pts)
        if not clean_rings:
            return
        seen.add(pid)
        polygons.append(
            {
                "id": pid,
                "name": tags.get("name") or "",
                "kind": tags.get("natural") or tags.get("waterway") or tags.get("landuse") or "water",
                "rings": clean_rings,
            }
        )

    for element in elements:
        if element.get("type") == "way":
            tags = element.get("tags", {})
            is_water = (
                tags.get("natural") in ("water", "bay")
                or tags.get("waterway") == "riverbank"
                or tags.get("landuse") in ("reservoir", "basin")
            )
            if not is_water:
                continue
            coords = _way_coords(element)
            if len(coords) >= 4 and coords[0] == coords[-1]:
                add_polygon(f"w{element['id']}", tags, [coords])
        elif element.get("type") == "relation":
            tags = element.get("tags", {})
            is_water = (
                tags.get("natural") in ("water", "bay")
                or tags.get("waterway") == "riverbank"
                or tags.get("landuse") in ("reservoir", "basin")
            )
            if not is_water:
                continue
            outer_lines: list[list[tuple[float, float]]] = []
            inner_lines: list[list[tuple[float, float]]] = []
            for member in element.get("members", []):
                if member.get("type") != "way" or not member.get("geometry"):
                    continue
                pts = [(float(p["lon"]), float(p["lat"])) for p in member["geometry"]]
                if member.get("role") == "inner":
                    inner_lines.append(pts)
                else:
                    outer_lines.append(pts)
            rings = _stitch_rings(outer_lines) + _stitch_rings(inner_lines)
            if rings:
                add_polygon(f"r{element['id']}", tags, rings)
    polygons.sort(key=lambda p: p["id"])
    return polygons


def extract_slice(
    raw: dict[str, Any],
    meta: dict[str, Any],
    *,
    graph_bbox: tuple[float, float, float, float] = GRAPH_BBOX,
    view_bbox: tuple[float, float, float, float] = VIEW_BBOX,
) -> dict[str, Any]:
    """Turn Overpass elements into a RoadGraph, water polygons, coast and places."""
    elements = raw.get("elements", [])
    roads: list[dict[str, Any]] = []
    nodes_raw = []
    for element in elements:
        kind = element.get("type")
        if kind == "node":
            nodes_raw.append(element)
            continue
        if kind != "way":
            continue
        tags = element.get("tags", {})
        highway = str(tags.get("highway", ""))
        coords = _way_coords(element)
        if len(coords) < 2:
            continue
        if highway in ROAD_CLASSES:
            if _bbox_intersects(coords, graph_bbox):
                roads.append(element)
        elif _is_motor_ferry(tags, coords, graph_bbox):
            roads.append(element)

    # Keep a stable order before splitting.
    roads.sort(key=lambda w: int(w["id"]))
    way_nodes: dict[int, list[int]] = {}
    way_coords: dict[int, list[tuple[float, float]]] = {}
    node_use: dict[int, set[int]] = defaultdict(set)
    for element in roads:
        wid = int(element["id"])
        coords = _way_coords(element)
        raw_nodes = element.get("nodes") or []
        if len(raw_nodes) != len(coords):
            raw_nodes = [-(wid * 100_000 + i + 1) for i in range(len(coords))]
        ids = [int(n) for n in raw_nodes]
        way_nodes[wid] = ids
        way_coords[wid] = coords
        for nid in ids:
            node_use[nid].add(wid)
    split_nodes = {nid for nid, ways in node_use.items() if len(ways) > 1}

    edges: list[Edge] = []
    for element in roads:
        wid = int(element["id"])
        tags = element.get("tags", {})
        highway = str(tags.get("highway", ""))
        ferry = tags.get("route") == "ferry"
        if ferry:
            highway = "ferry"
        coords = way_coords[wid]
        ids = way_nodes[wid]
        cut_indices = [0]
        for i, nid in enumerate(ids):
            if 0 < i < len(ids) - 1 and nid in split_nodes:
                cut_indices.append(i)
        cut_indices.append(len(ids) - 1)
        cut_indices = sorted(set(cut_indices))
        oneway = _oneway(tags, highway, ferry)
        duration_s = parse_duration_s(tags.get("duration")) if ferry else None
        headway_s = parse_interval_s(tags.get("interval")) if ferry else None
        for seg_number, (i0, i1) in enumerate(zip(cut_indices[:-1], cut_indices[1:])):
            seg_coords = coords[i0 : i1 + 1]
            if len(seg_coords) < 2:
                continue
            length_m = polyline_length_m(seg_coords)
            if length_m < 0.05:
                continue
            if ferry and duration_s and duration_s > 0:
                # The tagged duration covers the whole ferry way. Split it in
                # proportion to segment length so every edge stays consistent.
                way_length = polyline_length_m(coords)
                fraction = length_m / way_length if way_length > 0 else 1.0
                freeflow_s = duration_s * fraction
                speed_kmh = length_m / freeflow_s * 3.6
                speed_source = "osm_duration"
            else:
                speed_kmh, speed_source = parse_maxspeed(tags, highway)
                freeflow_s = length_m / (speed_kmh / 3.6)
            edges.append(
                Edge(
                    edge_id=f"w{wid}:{seg_number:03d}",
                    way_id=wid,
                    from_node=ids[i0],
                    to_node=ids[i1],
                    highway=highway,
                    name=str(tags.get("name") or ""),
                    ref=str(tags.get("ref") or ""),
                    oneway=oneway,
                    ferry=ferry,
                    length_m=length_m,
                    maxspeed_kmh=speed_kmh,
                    maxspeed_source=speed_source,
                    freeflow_s=freeflow_s,
                    headway_s=headway_s,
                    geometry=tuple((round(x, 7), round(y, 7)) for x, y in seg_coords),
                    surface=str(tags.get("surface") or ""),
                )
            )

    sources = Counter(e.maxspeed_source for e in edges)
    classes = Counter(e.highway for e in edges)
    ferry_edges = [e for e in edges if e.ferry]
    nodes_count = len({n for e in edges for n in (e.from_node, e.to_node)})
    graph = RoadGraph(edges)
    hash_value = graph.graph_hash()

    source = str(meta.get("source") or "OpenStreetMap via Overpass API")
    source_kind = "pbf" if meta.get("pbf_path") else "overpass"
    manifest: dict[str, Any] = {
        "schema_version": "osm-twin.manifest/1.0",
        "graph_schema": GRAPH_SCHEMA_VERSION,
        "place": "Molde, Møre og Romsdal, Norway",
        "source": source,
        "source_kind": source_kind,
        "source_endpoint": meta.get("endpoint") or meta.get("source_url"),
        "source_url": meta.get("source_url") or meta.get("endpoint"),
        "source_query": meta.get("query", ""),
        "pbf_path": meta.get("pbf_path"),
        "pbf_sha256": meta.get("pbf_sha256"),
        "pbf_bytes": meta.get("pbf_bytes"),
        "pbf_header_timestamp": meta.get("pbf_header_timestamp"),
        "pbf_replication_sequence": meta.get("pbf_replication_sequence"),
        "pbf_filter": meta.get("filter"),
        "source_bbox_wgs84": meta.get("bbox_wgs84") or list(FETCH_BBOX),
        "source_timestamp_osm_base": meta.get("timestamp_osm_base"),
        "fetched_date": meta.get("fetched_date"),
        "raw_sha256": meta.get("sha256"),
        "raw_bytes": meta.get("bytes"),
        "licence": OSM_LICENCE,
        "attribution": OSM_ATTRIBUTION,
        "crs": "EPSG:4326 (lon/lat; haversine length in metres)",
        "graph_bbox_wgs84": list(graph_bbox),
        "view_bbox_wgs84": list(view_bbox),
        "nodes": nodes_count,
        "edges": len(edges),
        "ferry_edges": len(ferry_edges),
        "ferry_ways": sorted({e.way_id for e in ferry_edges}),
        "classes": dict(sorted(classes.items())),
        "maxspeed_sources": dict(sorted(sources.items())),
        "maxspeed_source_rule": "OSM maxspeed tag wins; otherwise road-class default; ferry duration tag wins for ferries",
        "graph_hash": hash_value,
        "data_level": meta.get("data_level", "cache"),
        "boundary": "OSM geometry and tags are real; speeds without tags and ferry wait are scenario assumptions",
        "notes": [
            "Edges are split at shared OSM nodes so routes follow graph edges.",
            "Ferry crossing uses the OSM Furneset - Molde way; no straight sea legs.",
            "Water polygons are OSM natural=water ways and relations; coastline is OSM natural=coastline.",
            "A sea mask buffers OSM natural=bay centerlines; buffer width is a display assumption.",
            "PBF ingest uses pyosmium and records the PBF SHA256 and header timestamp."
            if source_kind == "pbf" else "Overpass JSON is the fallback source for this slice.",
        ],
    }
    graph.manifest = manifest

    water = _water_polygons(elements, view_bbox)
    coastline = []
    for element in elements:
        if element.get("type") != "way":
            continue
        tags = element.get("tags", {})
        if tags.get("natural") != "coastline":
            continue
        coords = _way_coords(element)
        if len(coords) < 2 or not _bbox_intersects(coords, view_bbox):
            continue
        coastline.append(
            {
                "id": int(element["id"]),
                "name": tags.get("name") or "",
                "coords": [[round(x, 7), round(y, 7)] for x, y in coords],
            }
        )
    coastline.sort(key=lambda c: c["id"])

    bays = []
    for element in elements:
        if element.get("type") != "way":
            continue
        tags = element.get("tags", {})
        if tags.get("natural") != "bay":
            continue
        coords = _way_coords(element)
        if len(coords) < 2 or not _bbox_intersects(coords, view_bbox):
            continue
        bays.append(
            {
                "id": int(element["id"]),
                "name": tags.get("name") or "",
                "coords": [[round(x, 7), round(y, 7)] for x, y in coords],
            }
        )
    bays.sort(key=lambda b: b["id"])

    places = []
    for element in nodes_raw:
        tags = element.get("tags", {})
        if "place" not in tags or "name" not in tags:
            continue
        lon = float(element["lon"])
        lat = float(element["lat"])
        if not _point_in_bbox(lon, lat, view_bbox, 0.03):
            continue
        places.append(
            {
                "name": str(tags["name"]),
                "place": str(tags["place"]),
                "lon": round(lon, 7),
                "lat": round(lat, 7),
            }
        )
    places.sort(key=lambda p: (p["place"], p["name"], p["lon"], p["lat"]))
    manifest["water_polygons"] = len(water)
    manifest["coastline_ways"] = len(coastline)
    manifest["bay_centerlines"] = len(bays)
    manifest["places"] = len(places)
    return {"graph": graph, "manifest": manifest, "water": water, "coastline": coastline,
            "bays": bays, "places": places}


def write_bundle(out_dir: str | Path, bundle: dict[str, Any]) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    graph_path = out / "graph.parquet"
    bundle["graph"].write_parquet(graph_path)
    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(bundle["manifest"], indent=2, ensure_ascii=False), encoding="utf-8")
    places_path = out / "places.json"
    places_path.write_text(json.dumps(bundle["places"], indent=2, ensure_ascii=False), encoding="utf-8")
    water_path = out / "water.json"
    water_path.write_text(json.dumps(bundle["water"], separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    coast_path = out / "coastline.json"
    coast_path.write_text(json.dumps(bundle["coastline"], separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    return {
        "graph": graph_path,
        "manifest": manifest_path,
        "places": places_path,
        "water": water_path,
        "coastline": coast_path,
    }
