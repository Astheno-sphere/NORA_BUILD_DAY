#!/usr/bin/env python3
"""QGIS data the easy way. Three tiers, never blocks:
Tier 0 (stdlib only): split <place>.geojson into one GeoJSON per layer.
  QGIS opens GeoJSON directly: drag file in, or Layer > Add Layer > Vector.
Tier 1 (geopandas): also write <place>.gpkg (one file, all layers).
Tier 2 (momepy): also building morphometrics CSV. Optional, skip on error.
Usage: python qgis_easy.py alesund.geojson [outdir]
"""
import json, pathlib, sys, collections

src = pathlib.Path(sys.argv[1]); out = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else src.stem + "-qgis")
out.mkdir(parents=True, exist_ok=True)
fc = json.loads(src.read_text())
by = collections.defaultdict(list)
for f in fc["features"]:
    by[f.get("properties", {}).get("layer", "features")].append(f)
for layer, feats in sorted(by.items()):
    (out / f"{layer}.geojson").write_text(json.dumps(
        {"type": "FeatureCollection", "features": feats}))
    print(f"tier0 {layer}: {len(feats)} -> {out/layer}.geojson")
(out / "OPEN-IN-QGIS.txt").write_text(
    "1. Open QGIS. 2. Drag every .geojson in this folder onto the map "
    "(or Layer > Add Layer > Add Vector Layer). 3. Style road_edge by "
    "'score' (graduated), building by 'height_source' (categorized). "
    "CRS EPSG:4326; reproject to EPSG:25833 for metres. "
    "No QGIS? geojson.io / kepler.gl open the same files in a browser.\n")
try:
    import geopandas as gpd
    gdf = gpd.read_file(src)
    for layer, sub in gdf.groupby(gdf.get("layer", "features")):
        sub = sub.dropna(axis=1, how="all")
        for c in sub.columns:
            if c != "geometry" and sub[c].dtype == object:
                sub[c] = sub[c].astype(str).replace({"None": None, "nan": None})
        sub.to_file(out / f"{src.stem}.gpkg", layer=str(layer), driver="GPKG")
    print(f"tier1 gpkg -> {out/src.stem}.gpkg")
    try:
        import momepy
        b = gdf[gdf.get("layer") == "building"].to_crs(25833)
        b = b[b.geometry.geom_type.isin(["Polygon", "MultiPolygon"])].copy()
        b["area_m2"] = b.geometry.area
        b["compactness"] = momepy.circular_compactness(b)
        b["elongation"] = momepy.elongation(b)
        b.drop(columns="geometry").to_csv(out / "buildings-momepy.csv", index=False)
        print(f"tier2 momepy {len(b)} buildings -> buildings-momepy.csv; "
              f"area median {b.area_m2.median():.1f} m2")
    except Exception as e:
        print("tier2 momepy SKIPPED (label PARTIAL on plate):", e)
except Exception as e:
    print("tier1 geopandas SKIPPED, GeoJSON fallback is enough:", e)
    print("install: pip install geopandas momepy   (optional)")
print("done:", out)
