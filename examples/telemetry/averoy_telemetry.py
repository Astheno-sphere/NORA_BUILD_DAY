#!/usr/bin/env python3
"""Averoy telemetry GIS: OSM buildings+heights, water/landuse/roads/labels,
GPT salting params/triggers factored, aligned panels. Real data only;
missing sources labelled, heights only from OSM height/levels tags."""
import json, math, os, re
from datetime import datetime, timezone
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPoly, Rectangle, FancyArrow
from matplotlib.collections import PatchCollection, LineCollection

OUT = os.path.dirname(os.path.abspath(__file__))
BBOX = (63.0, 7.38, 63.165, 7.76)          # S,W,N,E fetch
VIEW = (7.40, 7.74, 63.005, 63.16)          # x0,x1,y0,y1 display (Averoy island)
NOW = datetime.now(timezone.utc)
NOWS = NOW.isoformat()
UA = {"User-Agent": "NORA-Averoy-telemetry/1.0 (research)"}

# ---------- fetch OSM layers (cache in /tmp for reruns) ----------
CACHE = "/tmp/averoy_osm_layers.json"
if os.path.exists(CACHE):
    osm = json.load(open(CACHE)); osm_src = "cache /tmp (fetched this session)"
else:
    b = ",".join(map(str, BBOX))
    q = f"""[out:json][timeout:120];(
     way["building"]({b}); way["building:part"]({b});
     way["natural"~"water|wood|scrub|heath|wetland|beach|rock"]({b});
     way["landuse"]({b}); way["leisure"~"park|pitch|common"]({b});
     way["natural"="coastline"]({b});
     node["place"~"town|village|hamlet|suburb|locality"]({b}););out geom;"""
    r = requests.post("https://overpass-api.de/api/interpreter",
                      data={"data": q}, headers=UA, timeout=180); r.raise_for_status()
    osm = r.json(); json.dump(osm, open(CACHE, "w")); osm_src = "live Overpass"

def parse_h(v):
    if v is None: return None
    m = re.search(r"[\d.]+", str(v)); return float(m.group()) if m else None

buildings, waters, landuses, coasts, places = [], [], [], [], []
for e in osm["elements"]:
    t = e.get("tags", {})
    if e["type"] == "node" and "place" in t:
        if t.get("name"): places.append({"name": t["name"], "place": t["place"],
                                         "lat": e["lat"], "lon": e["lon"],
                                         "pop": t.get("population")})
        continue
    geom = [(g["lon"], g["lat"]) for g in e.get("geometry", [])]
    if len(geom) < 2: continue
    if "building" in t or "building:part" in t:
        h, src = parse_h(t.get("height")), "height_tag"
        lv = parse_h(t.get("building:levels"))
        if h is None and lv: h, src = lv * 3.0, "levels_x3m_est"
        if h is None: src = "unknown_footprint_only"
        buildings.append({"id": e["id"], "geom": geom, "type": t.get("building", "part"),
                          "levels": lv, "height_m": h, "height_source": src,
                          "name": t.get("name"), "ref_bygningsnr": t.get("ref:bygningsnr")})
    elif t.get("natural") == "coastline":
        coasts.append(geom)
    elif t.get("natural") == "water":
        waters.append({"geom": geom, "name": t.get("name")})
    elif "landuse" in t or "natural" in t or "leisure" in t:
        landuses.append({"geom": geom, "kind": t.get("landuse") or t.get("natural") or t.get("leisure"),
                         "name": t.get("name")})

# ---------- reuse per-edge salting join ----------
summary = json.load(open(f"{OUT}/averoy-scientific-gis-2026-12-27.json"))
edges_gj = json.load(open(f"{OUT}/averoy-scientific-gis-2026-12-27.geojson"))
edges = edges_gj["features"]
top = summary["top_edges"][:8]

# ---------- fresh MET + derived triggers ----------
met = requests.get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                   params={"lat": 63.05323, "lon": 7.63192}, headers=UA, timeout=30).json()
ts = met["properties"]["timeseries"][:24]
cur = ts[0]["data"]["instant"]["details"]
temps = [x["data"]["instant"]["details"]["air_temperature"] for x in ts]
precip = sum(x["data"].get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0) for x in ts)
T, RH = cur["air_temperature"], cur["relative_humidity"]
a, bb = 17.27, 237.7
alpha = a * T / (bb + T) + math.log(RH / 100)
dew = bb * alpha / (a - alpha)
verdict = "NO SALTING TRIGGER" if min(temps) > 1 else "CHECK ROAD-SURFACE TEMP"
bh = [b for b in buildings if b["height_m"]]
stats = {"buildings": len(buildings), "height_tag": sum(b["height_source"] == "height_tag" for b in buildings),
         "levels_est": sum(b["height_source"] == "levels_x3m_est" for b in buildings),
         "unknown_h": sum(b["height_source"] == "unknown_footprint_only" for b in buildings),
         "max_h_m": max((b["height_m"] for b in bh), default=None),
         "water": len(waters), "landuse": len(landuses), "coastline_ways": len(coasts),
         "places": len(places), "road_edges": len(edges)}

# GPT-designed params: status factored in this build
PARAMS = [
 ("OSM road graph per-edge", "FETCHED", f"{len(edges)} edges joined"),
 ("OSM buildings + height/levels", "FETCHED", f"{stats['buildings']} bldg, {stats['height_tag']} h-tag, {stats['levels_est']} levels"),
 ("OSM water/landuse/coast/labels", "FETCHED", f"{stats['water']} water, {stats['landuse']} landuse, {stats['places']} places"),
 ("NVDB 540 AADT / heavy %", "FETCHED", "30/30 matched per edge"),
 ("NVDB 570 accidents + winter", "FETCHED", "369/408 matched per edge"),
 ("NVDB 60 bridges / 581 tunnels", "FETCHED", "37/46 bridges, 0 tunnels"),
 ("NVDB 105 speed limit", "FETCHED", "1573/1757 matched"),
 ("MET air T/RH/wind/precip 24h", "FETCHED", f"{T:.1f}C RH{RH:.0f}% min{min(temps):.1f}C"),
 ("Dew point / frost spread (derived)", "DERIVED", f"dew {dew:.1f}C spread {T-dew:.1f}K"),
 ("Kartverket DTM1 height", "PARTIAL", "top-40 edge centroids only"),
 ("Trafikkdata points", "PARTIAL", "33 locations, no hourly volumes"),
 ("DATEX road-surface T / friction", "MISSING", "account needed - dispatch truth"),
 ("Frost history / ERA5 backtest", "MISSING", "key absent in env"),
 ("Manual R610 dose floor/clauses", "MISSING", "repo A20/B15/C10 synthetic only"),
 ("Residual salt / brine / plough", "MISSING", "no measured residual"),
 ("ELRAPP event ledger / costs", "MISSING", "pilot-gated, not public"),
 ("Fleet/depot/hopper/shift", "MISSING", "winter_lab defaults only"),
 ("Graph routing / forbidden turns", "PARTIAL", "edges kept, no route solver run"),
]
TRIGGERS = [
 ("Air temp <= +1C (pre-salt window)", f"min24h {min(temps):.1f}C", min(temps) <= 1),
 ("Air temp <= 0C (ice formation)", f"now {T:.1f}C", T <= 0),
 ("Dew spread <= 1K (frost deposit)", f"{T-dew:.1f}K", T - dew <= 1),
 ("Precipitation 24h > 0 (wash-off)", f"{precip:.1f} mm", precip > 0),
 ("Humidity >= 90% (damp surface)", f"{RH:.1f}%", RH >= 90),
 ("Wind >= 10 m/s (blow-off/drift)", f"{cur['wind_speed']:.1f} m/s", cur["wind_speed"] >= 10),
 ("Bridge decks in top routes", f"{sum(e.get('bridges_nvdb',0) for e in top)} bridges", True),
 ("Road-surface temp (DATEX)", "NOT FETCHED", None),
]

# ---------- telemetry plate ----------
BG, PANEL, EDGE, TXT, MUT = "#0a0e12", "#10161d", "#263442", "#d9e6f0", "#8fa5b5"
CY, AM, GR, RD = "#38d6e8", "#ffb454", "#4ade80", "#f87171"
fig = plt.figure(figsize=(16, 10), dpi=200); fig.patch.set_facecolor(BG)

def panel(rect, title):
    ax = fig.add_axes(rect); ax.set_facecolor(PANEL); ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_color(EDGE); s.set_linewidth(1.2)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.add_patch(Rectangle((0, 92), 100, 8, fc="#16202a", ec="none"))
    ax.text(2, 96, title, color=CY, fontsize=10.5, weight="bold", va="center",
            family="DejaVu Sans Mono")
    return ax

def mono(ax, lines, y=88, dy=5.4, fs=8.2):
    for i, (txt, col) in enumerate(lines):
        ax.text(2, y - i * dy, txt, color=col, fontsize=fs, va="center",
                family="DejaVu Sans Mono")

# header
axh = fig.add_axes([0.008, 0.945, 0.984, 0.048]); axh.axis("off"); axh.set_xlim(0, 100); axh.set_ylim(0, 10)
axh.add_patch(Rectangle((0, 0), 100, 10, fc="#16202a", ec=EDGE))
axh.text(1, 5, "AVERØY  TELEMETRY GIS  ·  OSM BUILDINGS+HEIGHTS · WATER/LANDUSE/ROADS/LABELS · SALTING READINESS",
         color=TXT, fontsize=13, weight="bold", va="center", family="DejaVu Sans Mono")
axh.text(99, 5, verdict, color=GR if "NO" in verdict else AM, fontsize=12, weight="bold",
         va="center", ha="right", family="DejaVu Sans Mono")

# map
ax = fig.add_axes([0.008, 0.075, 0.575, 0.862]); ax.set_facecolor("#0a3049")
ax.set_xlim(VIEW[0], VIEW[1]); ax.set_ylim(VIEW[2], VIEW[3])
ax.set_aspect(1 / math.cos(math.radians(63.08)))
for s in ax.spines.values(): s.set_color(EDGE)
ax.tick_params(colors=MUT, labelsize=7)
LU = {"farmland": "#23301f", "grass": "#1d2f24", "forest": "#17301f", "wood": "#17301f",
      "residential": "#1b2430", "industrial": "#26222c", "wetland": "#17333a",
      "heath": "#2a2f1e", "scrub": "#1e2f22", "pitch": "#1d3a2a", "park": "#1d3a2a"}
ax.add_collection(PatchCollection([MplPoly(l["geom"], closed=True) for l in landuses if len(l["geom"]) > 2],
    fc=[LU.get(l["kind"], "#1a2733") for l in landuses if len(l["geom"]) > 2], ec="none", alpha=0.9, zorder=1))
ax.add_collection(PatchCollection([MplPoly(w["geom"], closed=True) for w in waters if len(w["geom"]) > 2],
    fc="#16405c", ec="#2b6a94", lw=0.4, zorder=2))
for c in coasts: ax.plot([p[0] for p in c], [p[1] for p in c], color="#3d7ea6", lw=0.7, zorder=3)
# land mask: flood-fill sea from corners, coastline as barrier (visual land/sea separation)
import numpy as np
from collections import deque
GW, GH = 900, 800
grid = np.zeros((GH, GW), dtype=np.uint8)
for c in coasts:
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        n = max(2, int(max(abs(x2-x1)/(VIEW[1]-VIEW[0])*GW, abs(y2-y1)/(VIEW[3]-VIEW[2])*GH)*2))
        for t in np.linspace(0, 1, n):
            gx = int((x1+(x2-x1)*t-VIEW[0])/(VIEW[1]-VIEW[0])*GW)
            gy = int((y1+(y2-y1)*t-VIEW[2])/(VIEW[3]-VIEW[2])*GH)
            for ddy in (-1,0,1):
                for ddx in (-1,0,1):
                    if 0 <= gx+ddx < GW and 0 <= gy+ddy < GH: grid[gy+ddy, gx+ddx] = 1
sea = np.zeros_like(grid); dq = deque()
for gx in range(GW):
    for gy in (0, GH-1):
        if not grid[gy, gx] and not sea[gy, gx]: sea[gy, gx] = 1; dq.append((gy, gx))
for gy in range(GH):
    for gx in (0, GW-1):
        if not grid[gy, gx] and not sea[gy, gx]: sea[gy, gx] = 1; dq.append((gy, gx))
while dq:
    gy, gx = dq.popleft()
    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
        ny, nx = gy+dy, gx+dx
        if 0 <= ny < GH and 0 <= nx < GW and not grid[ny, nx] and not sea[ny, nx]:
            sea[ny, nx] = 1; dq.append((ny, nx))
land = np.ma.masked_where(sea == 1, np.ones_like(grid, dtype=float))
ax.imshow(land, extent=[VIEW[0], VIEW[1], VIEW[2], VIEW[3]], origin="lower",
          cmap=matplotlib.colors.ListedColormap(["#2a4436"]), alpha=0.95, zorder=0, aspect="auto")
# buildings: footprint all; extrusion only where height known/levels-est
inview = [b for b in buildings if VIEW[0] <= b["geom"][0][0] <= VIEW[1] and VIEW[2] <= b["geom"][0][1] <= VIEW[3]]
ax.add_collection(PatchCollection([MplPoly(b["geom"], closed=True) for b in inview if len(b["geom"]) > 2],
    fc="#33465c", ec="#5a748f", lw=0.25, alpha=0.95, zorder=4))
ext = sorted([b for b in inview if b["height_m"]], key=lambda b: b["height_m"])
for b in ext:  # 2.5D offset proportional to height, labelled estimate where levels
    dx, dy = b["height_m"] * 0.000012, b["height_m"] * 0.000018
    top_poly = [(x + dx, y + dy) for x, y in b["geom"]]
    ax.add_patch(MplPoly(top_poly, closed=True, fc=AM if b["height_source"] == "height_tag" else CY,
                         ec="#0a0e12", lw=0.2, alpha=0.75, zorder=5))
# roads by class + score on primary/trunk
for cls, col, lw, z in [("service", "#3a4a5a", 0.35, 6), ("residential", "#54687c", 0.6, 7),
                        ("unclassified", "#54687c", 0.6, 7), ("tertiary", "#7d97ad", 0.9, 8),
                        ("secondary", "#a8c4da", 1.2, 9)]:
    segs = [f["geometry"]["coordinates"] for f in edges if f["properties"]["highway"] == cls]
    ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, zorder=z))
for f in edges:
    if f["properties"]["highway"] in ("primary", "trunk"):
        sc = f["properties"]["score"]
        col = RD if sc >= 70 else AM if sc >= 40 else "#e8f2fa"
        c = f["geometry"]["coordinates"]
        ax.plot([p[0] for p in c], [p[1] for p in c], color=col, lw=2.0, zorder=10, solid_capstyle="round")
for i, e in enumerate(top[:5], 1):
    lat, lon = e["centroid"]
    ax.plot(lon, lat, "o", ms=13, color=AM, mec="#0a0e12", zorder=12)
    ax.text(lon, lat, str(i), fontsize=7, weight="bold", ha="center", va="center", zorder=13)
# place labels, greedy de-collide
placed = []
for p in sorted(places, key=lambda p: {"town": 0, "village": 1, "suburb": 2, "hamlet": 3}.get(p["place"], 4)):
    if not (VIEW[0] < p["lon"] < VIEW[1] and VIEW[2] < p["lat"] < VIEW[3]): continue
    if any(abs(p["lon"] - x) < 0.035 and abs(p["lat"] - y) < 0.012 for x, y in placed): continue
    placed.append((p["lon"], p["lat"]))
    ax.text(p["lon"], p["lat"], p["name"], color="#e8f2fa", fontsize=8 if p["place"] in ("town", "village") else 6.5,
            weight="bold" if p["place"] in ("town", "village") else "normal", ha="right" if p["lon"] > 7.70 else "center", zorder=14,
            bbox=dict(boxstyle="round,pad=0.18", fc="#0a0e12", ec="none", alpha=0.65))
ax.annotate("", xy=(VIEW[1] - 0.012, VIEW[3] - 0.008), xytext=(VIEW[1] - 0.012, VIEW[3] - 0.028),
            arrowprops=dict(arrowstyle="-|>", color=TXT, lw=1.6))
ax.text(VIEW[1] - 0.012, VIEW[3] - 0.004, "N", color=TXT, ha="center", fontsize=10, weight="bold")
km_deg = 111.32 * math.cos(math.radians(63.08)); bar = 2 / km_deg
ax.plot([VIEW[0] + 0.01, VIEW[0] + 0.01 + bar], [VIEW[2] + 0.006] * 2, color=TXT, lw=3)
ax.text(VIEW[0] + 0.01 + bar / 2, VIEW[2] + 0.011, "2 km", color=TXT, ha="center", fontsize=8)
ax.text(VIEW[0] + 0.008, VIEW[3] - 0.01,
        f"buildings in view {len(inview)} · extruded h-known {len(ext)} (amber=height tag, cyan=levels×3m est)\n"
        f"roads {len(edges)} edges · red/amber = salting score ≥70/≥40 · EPSG:4326",
        color=MUT, fontsize=7.5, va="top", family="DejaVu Sans Mono",
        bbox=dict(boxstyle="round,pad=0.3", fc="#0a0e12", ec=EDGE, alpha=0.85))

# inset: Bruhagen building-height zoom (extrusion readable)
axi = fig.add_axes([0.015, 0.565, 0.20, 0.25]); axi.set_facecolor("#14231f")
ZX = (7.616, 7.634, 63.055, 63.067); axi.set_xlim(ZX[0], ZX[1]); axi.set_ylim(ZX[2], ZX[3])
axi.set_aspect(1 / math.cos(math.radians(63.06))); axi.set_xticks([]); axi.set_yticks([])
for sp in axi.spines.values(): sp.set_color(CY); sp.set_linewidth(1.4)
zb = [b for b in buildings if ZX[0] <= b["geom"][0][0] <= ZX[1] and ZX[2] <= b["geom"][0][1] <= ZX[3]]
axi.add_collection(PatchCollection([MplPoly(b["geom"], closed=True) for b in zb if len(b["geom"]) > 2],
    fc="#3d5875", ec="#7d97ad", lw=0.4, zorder=3))
for b in sorted([b for b in zb if b["height_m"]], key=lambda b: b["height_m"]):
    dx, dy = b["height_m"] * 0.00006, b["height_m"] * 0.00009
    axi.add_patch(MplPoly([(x+dx, y+dy) for x, y in b["geom"]], closed=True,
        fc=AM if b["height_source"] == "height_tag" else CY, ec="#0a0e12", lw=0.3, alpha=0.85, zorder=4))
for f in edges:
    c = f["geometry"]["coordinates"]
    if ZX[0] <= c[0][0] <= ZX[1] and ZX[2] <= c[0][1] <= ZX[3]:
        axi.plot([p[0] for p in c], [p[1] for p in c], color="#9db8cc", lw=0.6, zorder=2)
axi.text(ZX[0]+0.003, ZX[3]-0.003, f"INSET Bruhagen · buildings {len(zb)} · h-known {sum(1 for b in zb if b['height_m'])}",
         color=TXT, fontsize=7.5, weight="bold", va="top", family="DejaVu Sans Mono",
         bbox=dict(boxstyle="round,pad=0.25", fc="#0a0e12", ec="none", alpha=0.8))
# right panels, aligned grid x=0.592 w=0.40
ax1 = panel([0.592, 0.705, 0.40, 0.232], "01 · TRUE CONDITIONS + TRIGGERS  (MET live)")
lines = [(f"now {T:.1f}°C  RH {RH:.0f}%  wind {cur['wind_speed']:.1f} m/s  {cur['air_pressure_at_sea_level']:.0f} hPa  cloud {cur['cloud_area_fraction']:.0f}%", TXT),
         (f"24h min {min(temps):.1f}°C max {max(temps):.1f}°C precip {precip:.1f}mm dew {dew:.1f}°C", MUT)]
for name, val, hit in TRIGGERS:
    tag = "UNKNOWN" if hit is None else "TRIGGER" if hit else "  clear"
    col = AM if hit is None else RD if hit else GR
    lines.append((f"[{tag:7s}] {name:<38s} {val}", col))
mono(ax1, lines, y=86, dy=7.6, fs=8.0)

ax2 = panel([0.592, 0.475, 0.40, 0.222], "02 · TOP SALTING-READINESS EDGES  (per OSM edge)")
lines = [("#  ref/name                 score AADT  acc win br  km/h  len   h_m", CY)]
for i, e in enumerate(top, 1):
    nm = (e.get("name") or "")[:16]
    lines.append((f"{i}  F{e.get('ref') or '-'} {nm:<16s} {e['score']:5.1f} {e['aadt_max']:5d} {e['accidents']:4d} {e['acc_winter']:3d} "
                  f"{e['bridges_nvdb']:2d}  {e['speed_nvdb']:3d}  {e['length_m']/1000:4.2f} {e['height_m'] or 0:5.1f}", TXT))
lines.append(("score 35%AADT 20%acc 15%class 12%bridge 10%speed 8%len · NOT dispatch", MUT))
mono(ax2, lines, y=86, dy=8.2, fs=8.0)

ax3 = panel([0.592, 0.165, 0.40, 0.302], "03 · GPT PARAMS / FETCHES  —  FACTORED vs MISSING")
lines = []
for name, st, val in PARAMS:
    col = GR if st == "FETCHED" else CY if st == "DERIVED" else AM if st == "PARTIAL" else RD
    lines.append((f"[{st:7s}] {name:<34s} {val}", col))
mono(ax3, lines, y=87, dy=4.85, fs=7.6)

ax4 = panel([0.592, 0.075, 0.40, 0.082], "04 · REFERENCES / APIS / LICENCES")
mono(ax4, [("OSM Overpass ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0", MUT),
           ("NORA b51f50b salting_baseline/vegvesen_winter/winter_lab · gap audit 27Dec", MUT),
           ("height: OSM height tag | building:levels×3.0m est | else footprint only", MUT)],
     y=78, dy=24, fs=7.8)

axf = fig.add_axes([0.008, 0.008, 0.984, 0.058]); axf.axis("off"); axf.set_xlim(0, 100); axf.set_ylim(0, 10)
axf.add_patch(Rectangle((0, 0), 100, 10, fc=PANEL, ec=EDGE))
axf.text(1, 6.8, f"fetched {NOWS[:19]}Z · OSM {osm_src} · bbox {BBOX} · kommune 1554 Averøy · "
         f"buildings {stats['buildings']} (h-tag {stats['height_tag']}, levels-est {stats['levels_est']}, unknown {stats['unknown_h']}, max {stats['max_h_m']}m) · "
         f"water {stats['water']} landuse {stats['landuse']} coast {stats['coastline_ways']} places {stats['places']}",
         color=MUT, fontsize=7.4, family="DejaVu Sans Mono")
axf.text(1, 2.6, "INSTRUCTIONS: python3 averoy_telemetry_2026-12-27.py → plate+HTML+GeoJSON+JSON · hover HTML · QGIS style score/height_m · "
         "LIMITS: no DATEX surface-T/friction, residual, R610, ELRAPP — readiness, NOT dispatch",
         color=AM, fontsize=7.4, family="DejaVu Sans Mono")
fig.savefig(f"{OUT}/averoy-telemetry-gis-plate-2026-12-27.png", facecolor=BG)
plt.close(fig)

# ---------- GeoJSON combined ----------
feats = []
for b in buildings:
    if len(b["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [b["geom"]]},
                      "properties": {"layer": "building", "osm_id": b["id"], "building": b["type"],
                                     "levels": b["levels"], "height_m": b["height_m"],
                                     "height_source": b["height_source"], "name": b["name"]}})
for w in waters:
    if len(w["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [w["geom"]]},
                      "properties": {"layer": "water", "name": w["name"]}})
for l in landuses:
    if len(l["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [l["geom"]]},
                      "properties": {"layer": "landuse", "kind": l["kind"], "name": l["name"]}})
for f in edges:
    p = dict(f["properties"]); p["layer"] = "road_edge"
    feats.append({"type": "Feature", "geometry": f["geometry"], "properties": p})
json.dump({"type": "FeatureCollection", "features": feats},
          open(f"{OUT}/averoy-telemetry-gis-2026-12-27.geojson", "w"))

out = {"place": "Averøy", "kommune": 1554, "fetched_utc": NOWS, "verdict": verdict,
       "conditions": {"temp_c": T, "rh_pct": RH, "wind_ms": cur["wind_speed"], "dew_c": round(dew, 2),
                      "min24_c": min(temps), "max24_c": max(temps), "precip24_mm": round(precip, 2)},
       "triggers": [{"name": n, "value": v, "hit": h} for n, v, h in TRIGGERS],
       "params": [{"name": n, "status": s, "detail": v} for n, s, v in PARAMS],
       "stats": stats, "top_edges": top,
       "provenance": {"OSM": osm_src + " ODbL", "MET": "api.met.no compact CC BY 4.0",
                      "edges": "averoy-scientific-gis-2026-12-27.geojson (NVDB join)"}}
json.dump(out, open(f"{OUT}/averoy-telemetry-gis-2026-12-27.json", "w"), indent=1, ensure_ascii=False)

# ---------- HTML telemetry (canvas, aligned CSS grid) ----------
def simp(geom): return [[round(x, 5), round(y, 5)] for x, y in geom]
html_data = {"buildings": [{"g": simp(b["geom"]), "h": b["height_m"], "s": b["height_source"]} for b in inview],
             "water": [simp(w["geom"]) for w in waters], "land": [{"g": simp(l["geom"]), "k": l["kind"]} for l in landuses],
             "roads": [{"g": simp(f["geometry"]["coordinates"]), "c": f["properties"]["highway"],
                        "sc": f["properties"]["score"], "n": f["properties"].get("name"),
                        "r": f["properties"].get("ref")} for f in edges],
             "places": places, "view": VIEW}
rows_p = "".join(f"<tr><td class='{s.lower()}'>{s}</td><td>{n}</td><td>{v}</td></tr>" for n, s, v in PARAMS)
rows_t = "".join(f"<tr><td>{'UNKNOWN' if h is None else 'TRIGGER' if h else 'clear'}</td><td>{n}</td><td>{v}</td></tr>"
                 for n, v, h in TRIGGERS)
rows_e = "".join(f"<tr><td>{i}</td><td>F{e.get('ref') or '-'}</td><td>{e.get('name') or ''}</td><td>{e['score']}</td>"
                 f"<td>{e['aadt_max']}</td><td>{e['accidents']}</td><td>{e['bridges_nvdb']}</td><td>{e['speed_nvdb']}</td></tr>"
                 for i, e in enumerate(top, 1))
html = f"""<!doctype html><meta charset=utf-8><title>Averøy telemetry GIS</title>
<style>body{{background:#0a0e12;color:#d9e6f0;font:13px 'DejaVu Sans Mono',monospace;margin:8px}}
.grid{{display:grid;grid-template-columns:58% 42%;gap:8px}} .panel{{background:#10161d;border:1px solid #263442;padding:8px}}
h1{{font-size:16px}} h2{{color:#38d6e8;font-size:13px;margin:2px 0 8px}} table{{width:100%;border-collapse:collapse}}
td{{padding:2px 4px;border-bottom:1px solid #1c2836;text-align:left}} .fetched{{color:#4ade80}}
.partial,.derived{{color:#ffb454}} .missing{{color:#f87171}} canvas{{width:100%;background:#0c2634}}</style>
<h1>AVERØY TELEMETRY GIS · {verdict} · {T:.1f}°C RH{RH:.0f}% dew {dew:.1f}°C · fetched {NOWS[:19]}Z</h1>
<div class=grid><div class=panel><h2>MAP · buildings+heights / water / landuse / roads / labels (hover road)</h2>
<canvas id=m width=1100 height=820></canvas><div id=hov>amber=height tag · cyan=levels×3m est · grey footprint=height unknown</div></div>
<div><div class=panel><h2>TRIGGERS</h2><table>{rows_t}</table></div>
<div class=panel><h2>TOP EDGES</h2><table><tr><td>#</td><td>ref</td><td>name</td><td>score</td><td>AADT</td><td>acc</td><td>br</td><td>km/h</td></tr>{rows_e}</table></div>
<div class=panel><h2>GPT PARAMS</h2><table>{rows_p}</table></div>
<div class=panel><h2>REFERENCES</h2>OSM ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0<br>
Limits: no DATEX surface-T/friction, residual, R610, ELRAPP — readiness, NOT dispatch.</div></div></div>
<script>const D={json.dumps(html_data)};
const c=document.getElementById('m'),x=c.getContext('2d'),[X0,X1,Y0,Y1]=D.view;
const px=p=>[(p[0]-X0)/(X1-X0)*c.width,(Y1-p[1])/(Y1-Y0)*c.height];
function poly(g,fill,stroke){{x.beginPath();g.forEach((p,i)=>{{let[a,b]=px(p);i?x.lineTo(a,b):x.moveTo(a,b)}});x.closePath();
 if(fill){{x.fillStyle=fill;x.fill()}} if(stroke){{x.strokeStyle=stroke;x.stroke()}}}}
D.land.forEach(l=>poly(l.g,'#1c2b22')); D.water.forEach(g=>poly(g,'#16405c','#2b6a94'));
D.buildings.forEach(b=>poly(b.g,'#33465c','#5a748f'));
D.buildings.filter(b=>b.h).forEach(b=>poly(b.g.map(p=>[p[0]+b.h*0.000012,p[1]+b.h*0.000018]),
 b.s=='height_tag'?'rgba(255,180,84,.8)':'rgba(56,214,232,.7)'));
D.roads.forEach(r=>{{x.beginPath();r.g.forEach((p,i)=>{{let[a,b]=px(p);i?x.lineTo(a,b):x.moveTo(a,b)}});
 x.strokeStyle=(r.c=='primary'||r.c=='trunk')?(r.sc>=70?'#f87171':r.sc>=40?'#ffb454':'#e8f2fa'):'#54687c';
 x.lineWidth=(r.c=='primary'||r.c=='trunk')?2.4:0.7;x.stroke()}});
x.fillStyle='#e8f2fa';x.font='11px monospace';
D.places.forEach(p=>{{if(p.lon>X0&&p.lon<X1&&p.lat>Y0&&p.lat<Y1){{let[a,b]=px([p.lon,p.lat]);x.fillText(p.name,a,b)}}}});
c.onmousemove=e=>{{let r=c.getBoundingClientRect(),mx=(e.clientX-r.left)/r.width*c.width,my=(e.clientY-r.top)/r.height*c.height,best=null,bd=1e9;
 D.roads.forEach(rd=>rd.g.forEach(p=>{{let[a,b]=px(p),d=(a-mx)**2+(b-my)**2;if(d<bd){{bd=d;best=rd}}}}));
 if(best)document.getElementById('hov').textContent=`F${{best.r||'-'}} ${{best.n||''}} ${{best.c}} score ${{best.sc}}`;}};
</script>"""
open(f"{OUT}/averoy-telemetry-gis-2026-12-27.html", "w").write(html)
print("done", stats, verdict, f"T{T} dew{dew:.1f} precip{precip:.1f}")
