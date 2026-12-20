"""Scene contract: one JSON drives Cesium, deck.gl/MapLibre and offline canvas.

Built only from real twin artifacts on disk. Missing artifacts -> available
False, never invented geometry. Every layer carries provenance + licence.
"""
from __future__ import annotations
import csv, json
from pathlib import Path

SCHEMA = "nora.scene/1.0"
LICENCES = [
    {"name": "CesiumJS", "licence": "Apache-2.0", "use": "3D globe/twin view (CDN, optional)"},
    {"name": "deck.gl", "licence": "MIT", "use": "2.5D layers (CDN, optional)"},
    {"name": "MapLibre GL JS", "licence": "BSD-3-Clause", "use": "2D map (CDN, optional)"},
    {"name": "DuckDB", "licence": "MIT", "use": "spatial SQL export (optional dependency)"},
    {"name": "QGIS", "licence": "GPL-2.0+", "use": "desktop GIS; consumes exported GeoJSON, not bundled"},
    {"name": "OpenStreetMap data", "licence": "ODbL 1.0", "use": "graph/route/coastline; attribution required"},
]

def _load(p):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError): return None

def build_scene(place: str, out_dir) -> dict:
    base = Path(out_dir) / "osm" / place
    manifest = _load(base / "manifest.json")
    route = _load(base / "route.geojson")
    if not manifest or not route:
        return {"schema": SCHEMA, "available": False, "place": place,
                "detail": f"No twin artifact on disk. Build it with: nbd osm slice {place}",
                "data_level": "unverified", "licences": LICENCES}
    prov = {"source": manifest.get("source"), "source_timestamp_osm_base": manifest.get("source_timestamp_osm_base"),
            "fetched_date": manifest.get("fetched_date"), "licence": manifest.get("licence"),
            "attribution": manifest.get("attribution"), "graph_hash": manifest.get("graph_hash"),
            "data_level": "cache"}
    layers = []
    # road-graph layer from graph.parquet (real OSM edges)
    roads = _road_features(base / "graph.parquet")
    if roads:
        layers.append({"id": "road_graph", "kind": "geojson", "role": "road_graph",
                       "provenance": prov, "feature_count": len(roads),
                       "geojson": {"type": "FeatureCollection", "features": roads}})
    layers.append({"id": "route", "kind": "geojson", "role": "route", "provenance": prov,
                   "feature_count": len(route.get("features", [])), "geojson": route})
    coast = _load(base / "coastline.json") or []
    coast_feats = [{"type": "Feature", "properties": {"role": "coastline", "osm_id": c.get("id")},
                    "geometry": {"type": "LineString", "coordinates": c.get("coords") or []}}
                   for c in coast if c.get("coords")]
    if coast_feats:
        layers.append({"id": "coastline", "kind": "geojson", "role": "coastline", "provenance": prov,
                       "feature_count": len(coast_feats),
                       "geojson": {"type": "FeatureCollection", "features": coast_feats}})
    frames = _transient(base / "twin_state.csv")
    return {"schema": SCHEMA, "available": True, "place": place, "data_level": "cache",
            "bbox_wgs84": manifest.get("view_bbox_wgs84") or manifest.get("graph_bbox_wgs84"),
            "manifest": {k: manifest.get(k) for k in ("place","nodes","edges","ferry_edges","classes")},
            "provenance": prov, "layers": layers,
            "transient": {"provenance": {**prov, "note": "scenario estimate: ferry wait=headway/2, not timetable"},
                          "frame_count": len(frames), "frames": frames},
            "licences": LICENCES,
            "renderers": ["cesium", "deckgl-maplibre", "offline-canvas"]}

def _road_features(parquet_path):
    try:
        import pyarrow.parquet as pq
        t = pq.read_table(parquet_path, columns=["edge_id","highway","name","ferry","length_m","geometry_json"])
    except Exception:
        return []
    feats = []
    for row in t.to_pylist():
        try: coords = json.loads(row["geometry_json"])
        except (ValueError, TypeError): continue
        if len(coords) < 2: continue
        feats.append({"type": "Feature",
                      "properties": {"edge_id": row["edge_id"], "highway": row["highway"],
                                     "name": row["name"], "ferry": bool(row["ferry"]),
                                     "length_m": row["length_m"]},
                      "geometry": {"type": "LineString",
                                   "coordinates": [[round(c[0],5), round(c[1],5)] for c in coords]}})
    return feats

def _transient(csv_path):
    frames = []
    try:
        with open(csv_path, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                frames.append({"elapsed_s": float(r["elapsed_s"]), "timestamp": r["timestamp"],
                               "lat": float(r["lat"]), "lon": float(r["lon"]), "phase": r["phase"],
                               "speed_kmh": float(r["speed_kmh"]), "progress_frac": float(r["progress_frac"])})
    except (OSError, ValueError, KeyError):
        return []
    return frames

def export_gis(scene: dict, dest) -> dict:
    """QGIS-ready GeoJSON per layer + DuckDB spatial SQL. No fake data."""
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    written = []
    for layer in scene.get("layers", []):
        p = dest / f"{layer['id']}.geojson"
        p.write_text(json.dumps(layer["geojson"]), encoding="utf-8"); written.append(p.name)
    sql = ["-- DuckDB spatial (MIT). Run: duckdb -c \".read scene.sql\"",
           "INSTALL spatial; LOAD spatial;"]
    for name in written:
        table = name[:-8]
        sql.append(f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM ST_Read('{name}');")
    (dest / "scene.sql").write_text("\n".join(sql) + "\n", encoding="utf-8"); written.append("scene.sql")
    (dest / "scene.json").write_text(json.dumps({k: v for k, v in scene.items() if k != "layers"}), encoding="utf-8")
    written.append("scene.json")
    return {"written": written, "qgis": "open *.geojson layers in QGIS (GPL, not bundled)",
            "duckdb": "optional; SQL provided, duckdb not a hard dependency"}
