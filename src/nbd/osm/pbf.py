"""Ingest a dated OSM PBF extract into the same element shape as Overpass JSON.

The reader keeps only tags that the slice uses: roads, car ferries, water,
coastline and place nodes. Ways are kept when at least one node falls inside
the context box. Relations are kept when they carry a water or bay tag and at
least one member way is present. Geometry is attached from the PBF node table,
so no coordinates are invented.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .extract import CONTEXT_BBOX, FETCH_BBOX
from .graph import OSM_ATTRIBUTION, OSM_LICENCE, ROAD_CLASSES

PBF_PATH = Path(".cache/osm/vestlandet-latest.osm.pbf")
PBF_SOURCE_URL = "https://download.geofabrik.de/europe/norway.html"
PBF_NODE_PAD = 0.12  # degrees around the context box for ways that cross the edge


def _in_bbox(lon: float, lat: float, bbox: tuple[float, float, float, float]) -> bool:
    w, s, e, n = bbox
    return w <= lon <= e and s <= lat <= n


def _padded(bbox: tuple[float, float, float, float], pad: float) -> tuple[float, float, float, float]:
    w, s, e, n = bbox
    return (w - pad, s - pad, e + pad, n + pad)


def _relevant_way(tags: dict[str, Any]) -> bool:
    highway = str(tags.get("highway", ""))
    if highway in ROAD_CLASSES:
        return True
    if tags.get("route") == "ferry":
        return True
    if tags.get("natural") in ("water", "coastline", "bay"):
        return True
    if tags.get("waterway") == "riverbank":
        return True
    if tags.get("landuse") in ("reservoir", "basin"):
        return True
    return False


def _relevant_relation(tags: dict[str, Any]) -> bool:
    return (
        tags.get("natural") in ("water", "bay")
        or tags.get("waterway") == "riverbank"
        or tags.get("landuse") in ("reservoir", "basin")
    )


def _geometry(nodes: list[int], coords: dict[int, tuple[float, float]]) -> list[dict[str, float]] | None:
    if not nodes or any(nid not in coords for nid in nodes):
        return None
    return [{"lat": round(coords[nid][1], 7), "lon": round(coords[nid][0], 7)} for nid in nodes]


def _collect(path: Path, bbox: tuple[float, float, float, float], context_bbox: tuple[float, float, float, float]) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        import osmium
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise RuntimeError("PBF ingest needs the 'osmium' package; install nbd[pbf]") from exc

    node_bbox = _padded(context_bbox, PBF_NODE_PAD)
    nodes: dict[int, tuple[float, float]] = {}
    places: dict[int, dict[str, Any]] = {}
    ways: dict[int, tuple[dict[str, Any], list[int]]] = {}
    relations: dict[int, tuple[dict[str, Any], list[tuple[str, int, str]]]] = {}

    class Collector(osmium.SimpleHandler):
        def node(self, n: Any) -> None:
            if not n.location.valid():
                return
            lon, lat = float(n.location.lon), float(n.location.lat)
            if not _in_bbox(lon, lat, node_bbox):
                return
            nodes[int(n.id)] = (lon, lat)
            tags = dict(n.tags)
            if tags.get("place") and tags.get("name") and _in_bbox(lon, lat, context_bbox):
                places[int(n.id)] = {"lon": round(lon, 7), "lat": round(lat, 7), "tags": tags}

        def way(self, w: Any) -> None:
            tags = dict(w.tags)
            if not _relevant_way(tags):
                return
            refs = [int(nd.ref) for nd in w.nodes]
            if not refs or not any(nid in nodes for nid in refs):
                return
            ways[int(w.id)] = (tags, refs)

        def relation(self, r: Any) -> None:
            tags = dict(r.tags)
            if not _relevant_relation(tags):
                return
            members = [(str(m.type), int(m.ref), str(m.role or "")) for m in r.members if m.type == "w"]
            if members:
                relations[int(r.id)] = (tags, members)

    Collector().apply_file(str(path))
    header = osmium.FileProcessor(str(path)).header
    timestamp = header.get("osmosis_replication_timestamp") or header.get("timestamp") or "unknown"
    sequence = header.get("osmosis_replication_sequence_number")

    elements: list[dict[str, Any]] = []
    for nid in sorted(places):
        p = places[nid]
        elements.append({"type": "node", "id": nid, "lon": p["lon"], "lat": p["lat"], "tags": p["tags"]})
    for wid in sorted(ways):
        tags, refs = ways[wid]
        geom = _geometry(refs, nodes)
        if geom is None or len(geom) < 2:
            continue
        elements.append({"type": "way", "id": wid, "nodes": refs, "geometry": geom, "tags": tags})
    for rid in sorted(relations):
        tags, members = relations[rid]
        out_members = []
        for mtype, ref, role in members:
            if mtype != "w" or ref not in ways:
                continue
            geom = _geometry(ways[ref][1], nodes)
            if geom is None or len(geom) < 2:
                continue
            out_members.append({"type": "way", "ref": ref, "role": role, "geometry": geom})
        if out_members:
            elements.append({"type": "relation", "id": rid, "tags": tags, "members": out_members})

    raw = {"osm3s": {"timestamp_osm_base": timestamp}, "elements": elements}
    payload = path.read_bytes()
    meta = {
        "endpoint": f"pbf:{path}",
        "source": "OpenStreetMap via Geofabrik PBF",
        "source_url": PBF_SOURCE_URL,
        "pbf_path": str(path),
        "pbf_sha256": hashlib.sha256(payload).hexdigest(),
        "pbf_bytes": len(payload),
        "pbf_header_timestamp": timestamp,
        "pbf_replication_sequence": sequence,
        "bbox_wgs84": list(bbox),
        "context_bbox_wgs84": list(context_bbox),
        "timestamp_osm_base": timestamp,
        "fetched_date": str(timestamp)[:10] if timestamp != "unknown" else None,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "bytes": len(payload),
        "licence": OSM_LICENCE,
        "attribution": OSM_ATTRIBUTION,
        "data_level": "cache",
        "filter": "pyosmium SimpleHandler; roads, ferries, water, coastline and places; bbox clip",
    }
    return raw, meta


def load_pbf(
    path: str | Path = PBF_PATH,
    *,
    bbox: tuple[float, float, float, float] = FETCH_BBOX,
    context_bbox: tuple[float, float, float, float] = CONTEXT_BBOX,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read a PBF file and return Overpass-shaped elements plus provenance."""
    pbf = Path(path)
    if not pbf.is_file():
        raise FileNotFoundError(f"PBF file not found: {pbf}")
    return _collect(pbf, bbox, context_bbox)


def write_pbf_cache(
    raw: dict[str, Any],
    meta: dict[str, Any],
    raw_path: str | Path,
    meta_path: str | Path,
) -> tuple[Path, Path]:
    """Write the PBF-derived elements and metadata to the normal cache paths."""
    raw_file = Path(raw_path)
    meta_file = Path(meta_path)
    raw_file.parent.mkdir(parents=True, exist_ok=True)
    meta_file.parent.mkdir(parents=True, exist_ok=True)
    raw_file.write_text(json.dumps(raw, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    meta_file.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return raw_file, meta_file
