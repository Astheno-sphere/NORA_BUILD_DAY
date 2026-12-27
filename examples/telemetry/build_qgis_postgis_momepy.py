#!/usr/bin/env python3
"""Averoy: GeoPackage + QGIS project + DuckDB spatial + momepy morphometrics.
Input: averoy-telemetry-gis-2026-12-27.geojson (real OSM/NVDB join, EPSG:4326).
All metric computation in EPSG:25833 (UTM33N). Heights never invented.
"""
import json, pathlib
import geopandas as gpd
import pandas as pd
import momepy
import duckdb

HERE = pathlib.Path(__file__).parent
SRC = HERE / "averoy-telemetry-gis-2026-12-27.geojson"
GPKG = HERE / "averoy-qgis-2026-12-27.gpkg"
OUT = {}

gdf = gpd.read_file(SRC)
print("features", len(gdf), gdf["layer"].value_counts().to_dict())
print("cols", list(gdf.columns))

layers = {}
for name, sub in gdf.groupby("layer"):
    sub = sub.copy()
    # drop all-null cols, stringify objects for GPKG
    sub = sub.dropna(axis=1, how="all")
    for c in sub.columns:
        if c != "geometry" and sub[c].dtype == object:
            sub[c] = sub[c].astype(str).replace({"None": None, "nan": None})
    layers[name] = sub
    sub.to_file(GPKG, layer=name, driver="GPKG")
    OUT[name] = len(sub)
print("gpkg layers", OUT)

# --- momepy morphometrics on buildings (EPSG:25833) ---
b = layers["building"].to_crs(25833).copy()
b = b[b.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].reset_index(drop=True)
b["area_m2"] = b.geometry.area
b["perimeter_m"] = b.geometry.length
b["circular_compactness"] = momepy.circular_compactness(b)
b["elongation"] = momepy.elongation(b)
b["orientation_deg"] = momepy.orientation(b)
b["corners"] = momepy.corners(b)
try:
    b["shared_wall_ratio"] = momepy.shared_walls(b)
except Exception as e:
    print("shared walls skipped", e)
# height-known subset volume proxy (labelled, estimate where levels_x3m)
hk = b[b["height_m"].notna()].copy()
hk["volume_proxy_m3"] = hk["area_m2"] * hk["height_m"].astype(float)
morph = {
    "buildings": int(len(b)),
    "area_m2_median": float(b.area_m2.median()),
    "area_m2_p90": float(b.area_m2.quantile(.9)),
    "compactness_median": float(b.circular_compactness.median()),
    "elongation_median": float(b.elongation.median()),
    "height_known": int(len(hk)),
    "height_unknown": int(len(b) - len(hk)),
    "volume_proxy_m3_height_known_only": float(hk.volume_proxy_m3.sum()),
}
print("morph", morph)
b_out = b.drop(columns=[c for c in b.columns if c not in
    ["osm_id","building","levels","height_m","height_source","name","area_m2",
     "perimeter_m","circular_compactness","elongation","orientation_deg","corners",
     "shared_wall_ratio","geometry"]], errors="ignore")
b_out.to_crs(4326).to_file(GPKG, layer="building_momepy", driver="GPKG")
b_out.drop(columns="geometry").to_csv(HERE/"averoy-momepy-buildings-2026-12-27.csv", index=False)

# --- DuckDB spatial queries on the GeoPackage/GeoJSON ---
con = duckdb.connect()
con.execute("INSTALL spatial; LOAD spatial;")
q = {}
q["layer_counts"] = con.execute(f"""
  SELECT layer, count(*) n FROM ST_Read('{SRC}') GROUP BY layer ORDER BY n DESC
""").fetchall()
roads = "road_edge" if "road_edge" in layers else None
print("road layer", roads, list(layers))
if roads:
    cols = list(layers[roads].columns)
    print("road cols", cols)
    if "score" in cols:
        q["top_edges"] = con.execute(f"""
          SELECT * FROM ST_Read('{GPKG}', layer='{roads}')
          ORDER BY score DESC LIMIT 5""").fetchdf().drop(columns=["geom"], errors="ignore").to_dict("records")
    # buildings within 50m of top-scored edges: buffer in degrees approx via ST_DWithin on transformed? DuckDB geom is 4326; use approx 0.00045 deg ~50m lat
    q["buildings_near_roads_note"] = "approx degree buffer, see PostGIS SQL for metric ST_DWithin in EPSG:25833"
print(q.get("layer_counts"))

summary = {"gpkg_layers": OUT, "morphometrics_momepy_1.0.0": morph,
           "duckdb_layer_counts": q["layer_counts"],
           "crs_input": "EPSG:4326", "crs_metric": "EPSG:25833",
           "source": SRC.name}
(HERE/"averoy-qgis-postgis-momepy-summary-2026-12-27.json").write_text(
    json.dumps(summary, indent=1, default=str))
print(json.dumps(summary, indent=1, default=str))
