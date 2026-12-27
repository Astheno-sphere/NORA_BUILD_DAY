#!/usr/bin/env python3
"""Averoy QGIS/PostGIS/momepy/maps plate — telemetry + Abhinav grades.
Data: averoy-qgis-2026-12-27.gpkg (OSM/NVDB fetched 2026-12-27),
averoy-momepy-buildings-2026-12-27.csv. Q2/Q3/Q5 executed locally in
geopandas (EPSG:25833); PostGIS SQL equivalent NOT executed (no server).
Heights unknown stay unknown. Readiness, not dispatch."""
import json
import geopandas as gpd
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
import matplotlib.gridspec as gs

BASE = "/home/hatch/workspace/goals/nora-problem-solving-day-oslo/files"
GPKG = f"{BASE}/averoy-qgis-2026-12-27.gpkg"

bld = gpd.read_file(GPKG, layer="building")
road = gpd.read_file(GPKG, layer="road_edge")
water = gpd.read_file(GPKG, layer="water")
land = gpd.read_file(GPKG, layer="landuse")
mom = pd.read_csv(f"{BASE}/averoy-momepy-buildings-2026-12-27.csv")
print({k: len(v) for k, v in dict(building=bld, road=road, water=water, landuse=land).items()})
print("road cols:", list(road.columns))
print("bld cols:", list(bld.columns))

# ---- executed spatial queries (local geopandas, EPSG:25833) ----
b_m = bld.to_crs(25833); r_m = road.to_crs(25833)
top100 = r_m.nlargest(100, "score")
buf = top100.copy(); buf["geometry"] = buf.geometry.buffer(50)
joined = gpd.sjoin(b_m, buf[["geometry"]], predicate="intersects", how="inner")
q2_n = joined.index.nunique()
q2_h = b_m.loc[joined.index.unique()]
q2_hk = int(q2_h["height_m"].notna().sum()) if "height_m" in q2_h else 0
bridge_edges = r_m[r_m.get("bridges_nvdb", 0) > 0] if "bridges_nvdb" in r_m else r_m.iloc[0:0]
r_m["len_km"] = r_m.geometry.length / 1000
q5 = r_m.groupby("highway")["len_km"].agg(["count", "sum"]).sort_values("sum", ascending=False)
top5 = road.nlargest(5, "score")
stats = dict(q2_buildings_50m_top100=int(q2_n), q2_height_known=q2_hk,
             bridge_edges=int(len(bridge_edges)),
             road_km_total=round(float(r_m.len_km.sum()), 1),
             q5_top=q5.head(5).round(1).to_dict("index"))
print(json.dumps(stats, indent=1, default=str))
json.dump(stats, open(f"{BASE}/averoy-qgis-momepy-plate-stats-2026-12-27.json", "w"), indent=1, default=str)

# ================= TELEMETRY PLATE =================
BG, PANEL, EDGE = "#0a0e12", "#10161d", "#263442"
TXT, MUT, CYAN, AMBER, GREEN, RED = "#d9e6f0", "#8fa5b5", "#38d6e8", "#ffb454", "#4ade80", "#f87171"
plt.rcParams.update({"font.family": "DejaVu Sans Mono", "text.color": TXT,
                     "axes.edgecolor": EDGE, "axes.labelcolor": MUT,
                     "xtick.color": MUT, "ytick.color": MUT})
fig = plt.figure(figsize=(19.2, 12.0), dpi=150); fig.patch.set_facecolor(BG)
grid = gs.GridSpec(3, 4, figure=fig, left=0.025, right=0.985, top=0.90, bottom=0.055,
                   wspace=0.28, hspace=0.55, width_ratios=[2.15, 1, 1, 1.15],
                   height_ratios=[1.25, 1, 0.9])

fig.text(0.025, 0.965, "AVERØY — QGIS / PostGIS / momepy / MAPS", fontsize=21, weight="bold")
fig.text(0.025, 0.938, "GeoPackage layers · morphometrics · spatial queries executed locally · EPSG:25833 metric / 4326 storage",
         fontsize=10.5, color=MUT)
fig.text(0.985, 0.965, "READINESS · NOT DISPATCH", fontsize=12, color=AMBER, ha="right", weight="bold")
fig.text(0.985, 0.938, "fetched 2026-12-27 · OSM ODbL · NVDB NLOD", fontsize=10, color=MUT, ha="right")

def panel(ax, title):
    ax.set_facecolor(PANEL)
    for s in ax.spines.values(): s.set_color(EDGE)
    ax.set_title(title, fontsize=11, color=CYAN, loc="left", pad=8, weight="bold")

# map (spans 2 rows)
ax = fig.add_subplot(grid[0:2, 0]); panel(ax, "01 MAP — GPKG LAYERS (QGIS PROJECT EPSG:25833)")
ax.set_facecolor("#0d161f"); land.plot(ax=ax, color="#1b2836", linewidth=0)
water.plot(ax=ax, color="#17455c", linewidth=0)
unk = bld[bld["height_source"] == "unknown_footprint_only"]
est = bld[bld["height_source"] == "levels_x3m_est"]
tag = bld[~bld["height_source"].isin(["unknown_footprint_only", "levels_x3m_est"])]
unk.plot(ax=ax, color="#5b7185", linewidth=0)
est.plot(ax=ax, color=CYAN, linewidth=0)
tag.plot(ax=ax, color=AMBER, linewidth=0)
road.plot(ax=ax, color="#33506b", linewidth=0.35)
hot = road[road["score"] >= road["score"].quantile(0.97)]
hot.plot(ax=ax, column="score", cmap="YlOrRd", linewidth=1.6, legend=False)
for i, (_, r) in enumerate(top5.iterrows(), 1):
    c = r.geometry.centroid
    ax.plot(c.x, c.y, "o", ms=13, mfc=BG, mec=AMBER, mew=1.4, zorder=6)
    ax.text(c.x, c.y, str(i), fontsize=8, color=AMBER, ha="center", va="center", zorder=7, weight="bold")
ax.set_axis_off(); ax.set_xlim(7.36,7.72); ax.set_ylim(63.005,63.145); ax.set_aspect(2.1)
ax.legend(handles=[Patch(color="#5b7185", label=f"building footprint, height UNKNOWN ({len(unk):,})"),
                   Patch(color=CYAN, label=f"height = levels×3 m ESTIMATE ({len(est):,})"),
                   Patch(color=AMBER, label=f"height tag ({len(tag):,})"),
                   Line2D([], [], color="#e34a33", lw=2, label="road edge score ≥ p97"),
                   Line2D([], [], color="#33506b", lw=1, label=f"road edges ({len(road):,})"),
                   Patch(color="#12303e", label=f"water ({len(water):,})"),
                   Patch(color="#16202a", label=f"landuse ({len(land):,})")],
          loc="lower left", fontsize=8.5, facecolor=PANEL, edgecolor=EDGE, labelcolor=TXT, framealpha=0.92)
ax.annotate("N ↑", xy=(0.965, 0.96), xycoords="axes fraction", fontsize=12, color=TXT, ha="right")

# layers table
ax = fig.add_subplot(grid[0, 1]); panel(ax, "02 GEOPACKAGE / QGIS LAYERS"); ax.axis("off")
rows = [("building", f"{len(bld):,}"), ("building_momepy", f"{len(mom):,}"),
        ("road_edge", f"{len(road):,}"), ("landuse", f"{len(land):,}"), ("water", f"{len(water):,}"),
        ("GPKG size", "12 MB"), ("QGIS project", ".qgs EPSG:25833"),
        ("QGIS binary", "NONE on VM")]
ax.table(cellText=rows, colLabels=["layer", "features"], loc="center", cellLoc="left",
         bbox=[0, 0.05, 1, 0.95]).auto_set_font_size(False)
for c in ax.tables[0].get_celld().values():
    c.set_facecolor(PANEL); c.set_edgecolor(EDGE); c.set_text_props(color=TXT, fontsize=8.5)

# morphometrics summary
ax = fig.add_subplot(grid[0, 2]); panel(ax, "03 momepy 1.0.0 MORPHOMETRICS"); ax.axis("off")
rows = [("buildings", f"{len(mom):,}"),
        ("area median / p90", f"{mom.area_m2.median():.1f} / {mom.area_m2.quantile(.9):.1f} m²"),
        ("compactness med.", f"{mom.circular_compactness.median():.3f}"),
        ("elongation med.", f"{mom.elongation.median():.3f}"),
        ("corners median", f"{mom.corners.median():.0f}"),
        ("h known/unknown", "1,645 / 12,311"),
        ("volume proxy", "2,290,573 m³"),
        ("height invented", "NEVER")]
ax.table(cellText=rows, colLabels=["metric", "value"], loc="center", cellLoc="left",
         bbox=[0, 0.05, 1, 0.95]).auto_set_font_size(False)
for c in ax.tables[0].get_celld().values():
    c.set_facecolor(PANEL); c.set_edgecolor(EDGE); c.set_text_props(color=TXT, fontsize=8.5)

# spatial queries
ax = fig.add_subplot(grid[0, 3]); panel(ax, "04 SPATIAL QUERIES — EXECUTED vs SQL"); ax.axis("off")
lines = [
    ("DuckDB spatial", "EXECUTED", GREEN), ("  layer counts", "13,956/4,657/966/256", MUT),
    ("Q1 top edges by score", "EXECUTED", GREEN),
    ("Q2 bldgs ≤50m top-100", f"{q2_n:,} ({q2_hk} h-known)", GREEN),
    ("Q3 bridge-deck edges", f"{len(bridge_edges):,} edges", GREEN),
    ("Q5 road km by class", f"{stats['road_km_total']} km total", GREEN),
    ("PostGIS Q1–Q5 + GiST", "SQL ONLY, NOT RUN", RED),
    ("  reason", "no PostGIS server on VM", MUT),
    ("QGIS render", "NOT VERIFIED", AMBER)]
y = 0.97
for a, b, col in lines:
    ax.text(0.0, y, a, fontsize=9, color=TXT, transform=ax.transAxes, va="top")
    ax.text(1.0, y, b, fontsize=9, color=col, transform=ax.transAxes, va="top", ha="right")
    y -= 0.108

# histograms
ax = fig.add_subplot(grid[1, 1]); panel(ax, "05 FOOTPRINT AREA m² (log)")
ax.hist(np.log10(mom.area_m2.clip(lower=1)), bins=42, color=CYAN, alpha=0.85)
ax.axvline(np.log10(mom.area_m2.median()), color=AMBER, lw=1.6, label=f"median {mom.area_m2.median():.0f} m²")
ax.set_xlabel("log10 area"); ax.legend(fontsize=8.5, facecolor=PANEL, edgecolor=EDGE, labelcolor=TXT)
ax = fig.add_subplot(grid[1, 2]); panel(ax, "06 COMPACTNESS / ELONGATION")
ax.hist(mom.circular_compactness, bins=36, color=GREEN, alpha=0.7, label="compactness")
ax.hist(mom.elongation, bins=36, color=AMBER, alpha=0.55, label="elongation")
ax.legend(fontsize=8.5, facecolor=PANEL, edgecolor=EDGE, labelcolor=TXT)
ax = fig.add_subplot(grid[1, 3]); panel(ax, "07 ROAD KM BY CLASS (Q5)")
q5h = q5.head(7)[::-1]
ax.barh(q5h.index, q5h["sum"], color=CYAN, alpha=0.85)
for i, v in enumerate(q5h["sum"]): ax.text(v + 2, i, f"{v:.0f}", fontsize=9, va="center")
ax.set_xlabel("km (EPSG:25833 length)")

# top edges table
ax = fig.add_subplot(grid[2, 0:2]); panel(ax, "08 TOP READINESS EDGES (Q1) — score = 35% AADT + 20% acc + 15% class + 12% bridge + 10% speed + 8% length")
ax.axis("off")
cols = [c for c in ["ref", "name", "score", "aadt_max", "accidents", "acc_winter", "bridges_nvdb", "speed_nvdb"] if c in top5]
cells = [[(f"{r[c]:.1f}" if c == "score" else str(r[c])[:26]) for c in cols] for _, r in top5.iterrows()]
cells = [[str(i + 1)] + row for i, row in enumerate(cells)]
ax.table(cellText=cells, colLabels=["#"] + cols, loc="center", cellLoc="left",
         bbox=[0, 0.0, 1, 1], colWidths=[0.05,0.07,0.20,0.09,0.12,0.12,0.12,0.13,0.10]).auto_set_font_size(False)
for c in ax.tables[0].get_celld().values():
    c.set_facecolor(PANEL); c.set_edgecolor(EDGE); c.set_text_props(color=TXT, fontsize=9.5)

# wiring / limits
ax = fig.add_subplot(grid[2, 2:4]); panel(ax, "09 WIRING + HONEST LIMITS"); ax.axis("off")
txt = ("QGIS: open averoy-qgis-2026-12-27.qgs → style road_edge by score,\n"
       "building by height_source. GPKG is the exchange layer.\n"
       "PostGIS: ogr2ogr load → geom_25833 + GiST → Q1–Q5 (SQL file).\n"
       "momepy: exposure/shadowing params for surface physics;\n"
       "tessellation next. Height-unknown stays NULL.\n"
       "MISSING labelled: DATEX road-surface/friction, Frost/ERA5,\n"
       "R610 dose floors, residual salt, ELRAPP, real fleet/depot.\n"
       "Verdict carried from telemetry fetch: NO SALTING TRIGGER\n"
       "(MET 5.2 °C) — readiness order only, NOT dispatch.")
ax.text(0, 1, txt, fontsize=10, color=TXT, transform=ax.transAxes, va="top", linespacing=1.55)

fig.text(0.025, 0.018, "Sources: OSM Overpass (ODbL) · NVDB 540/570/60/581/105 (NLOD) · MET/Kartverket (CC BY 4.0) · "
         "files: averoy-qgis-2026-12-27.gpkg/.qgs · averoy-momepy-buildings-2026-12-27.csv · averoy-postgis-duckdb-queries-2026-12-27.sql",
         fontsize=8.5, color=MUT)
out = f"{BASE}/averoy-qgis-postgis-momepy-telemetry-2026-12-27.png"
fig.savefig(out, facecolor=BG); print(out)

# ================= ABHINAV POSTER =================
CHAR, CREAM, TERRA = "#1C1A19", "#E8DFD0", "#C75B39"
fig = plt.figure(figsize=(12, 15), dpi=150); fig.patch.set_facecolor(CHAR)
ax = fig.add_axes([0.03, 0.28, 0.94, 0.56]); ax.set_facecolor(CHAR)
land.plot(ax=ax, color="#38322b", linewidth=0)
water.plot(ax=ax, color="#22333a", linewidth=0)
unk.plot(ax=ax, color="#a99a83", linewidth=0)
est.plot(ax=ax, color="#d9c9a3", linewidth=0)
tag.plot(ax=ax, color=TERRA, linewidth=0)
road.plot(ax=ax, color="#6b5f4e", linewidth=0.45)
hot.plot(ax=ax, color=TERRA, linewidth=1.7)
ax.set_axis_off(); ax.set_xlim(7.36,7.72); ax.set_ylim(63.005,63.145); ax.set_aspect(2.1)
fig.text(0.06, 0.925, "where the buildings stand, where the salt goes first",
         fontsize=15, style="italic", color=CREAM, family="DejaVu Serif")
fig.text(0.06, 0.895, "AVERØY · QGIS / momepy", fontsize=13, color=TERRA, weight="bold")
for i, (hexc, lab) in enumerate([("#1C1A19", "charcoal"), ("#E8DFD0", "cream"),
                                 ("#C75B39", "terracotta"), ("#8a7f6e", "unknown height")]):
    fig.patches.append(plt.Rectangle((0.06 + i * 0.16, 0.862), 0.035, 0.016,
                                     transform=fig.transFigure, facecolor=hexc, edgecolor=CREAM, lw=0.5))
    fig.text(0.10 + i * 0.16, 0.864, lab, fontsize=8.5, color=CREAM)
fig.text(0.06, 0.245, "13,956 buildings measured · median footprint 80 m² · height known 1,645, unknown 12,311 — never invented",
         fontsize=11.5, color=CREAM)
fig.text(0.06, 0.218, f"{q2_n:,} buildings within 50 m of the top-100 salting edges · {len(bridge_edges)} bridge-deck edges freeze first",
         fontsize=11.5, color=CREAM)
fig.text(0.06, 0.191, "DuckDB spatial executed · PostGIS SQL written, not executed · QGIS project in GeoPackage",
         fontsize=11.5, color="#b8ab94")
fig.text(0.06, 0.115, "AVERØY", fontsize=64, weight="bold", color=CREAM, family="DejaVu Serif")
fig.text(0.06, 0.075, "MORPHOMETRICS & READINESS", fontsize=20, color=TERRA, weight="bold")
fig.text(0.06, 0.038, "OSM ODbL · NVDB NLOD · fetched 2026-12-27 · readiness, not dispatch · DATEX road-surface UNKNOWN",
         fontsize=9.5, color="#b8ab94")
out2 = f"{BASE}/averoy-qgis-momepy-abhinav-2026-12-27.png"
fig.savefig(out2, facecolor=CHAR); print(out2)
