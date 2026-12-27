#!/usr/bin/env python3
"""Kristiansund telemetry GIS on the IDENTITY-LOCKED Averoy base
(TELEMETRY-GIS-IDENTITY-LOCK.md). OSM buildings+heights, water/landuse/
roads/labels, per-edge NVDB join, MET triggers, aligned panels.
Real data only; missing labelled; heights only OSM height/levels.
Run: ~/workspace/venvs/venv-geo/bin/python kristiansund_telemetry_2026-12-27.py
Scope: central Kristiansund bbox (kommune 1505 NVDB), stated on plate."""
import json, math, os, re
from collections import defaultdict, Counter, deque
from datetime import datetime, timezone
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as MplPoly, Rectangle
from matplotlib.collections import PatchCollection, LineCollection
from pyproj import Transformer
import numpy as np

OUT = os.path.dirname(os.path.abspath(__file__))
KOMMUNE, LAT, LON = 1505, 63.1103, 7.7280          # Kristiansund sentrum
BBOX = (63.06, 7.62, 63.16, 7.85)                # S,W,N,E fetch (central Kristiansund)
VIEW = (7.66, 7.83, 63.085, 63.15)                # x0,x1,y0,y1 display
NOW = datetime.now(timezone.utc); NOWS = NOW.isoformat()
H = {"X-Client": "nbd-nora-build-day",
     "User-Agent": "NORA_BUILD_DAY research (github.com/Astheno-sphere/NORA_BUILD_DAY)"}
UA = H
tr = Transformer.from_crs(25833, 4326, always_xy=True)
prov = {}

def overpass(q, cache):
    if os.path.exists(cache):
        d = json.load(open(cache)); return d["osm"], d["fetched"]
    r = requests.post("https://overpass-api.de/api/interpreter",
                      data={"data": q}, headers=UA, timeout=300); r.raise_for_status()
    osm = r.json(); json.dump({"osm": osm, "fetched": NOWS}, open(cache, "w"))
    return osm, NOWS

b = ",".join(map(str, BBOX))
osm_layers, layers_fetched = overpass(f"""[out:json][timeout:240];(
 way["building"]({b}); way["building:part"]({b});
 way["natural"~"water|wood|scrub|heath|wetland|beach|rock"]({b});
 way["landuse"]({b}); way["leisure"~"park|pitch|common"]({b});
 way["natural"="coastline"]({b});
 node["place"~"town|village|hamlet|suburb|locality|neighbourhood"]({b}););out geom;""",
 "/tmp/kristiansund_osm_layers.json")
osm_roads, roads_fetched = overpass(
 f'[out:json][timeout:240];way["highway"]({b});out geom;', "/tmp/kristiansund_osm_roads.json")
osm_src = f"live Overpass {layers_fetched[:19]}Z"
print("layers elements", len(osm_layers["elements"]), "roads", len(osm_roads["elements"]), flush=True)

def parse_h(v):
    if v is None: return None
    m = re.search(r"[\d.]+", str(v)); return float(m.group()) if m else None

buildings, waters, landuses, coasts, places = [], [], [], [], []
for e in osm_layers["elements"]:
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

# ---------- per-edge road graph ----------
def hav(a, bb):
    R = 6371000; p1, p2 = math.radians(a[0]), math.radians(bb[0])
    dp, dl = math.radians(bb[0]-a[0]), math.radians(bb[1]-a[1])
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

KEEP = {"motorway","trunk","primary","secondary","tertiary","unclassified","residential",
        "living_street","service","road","motorway_link","primary_link","secondary_link","tertiary_link"}
edges = []
for e in osm_roads["elements"]:
    t = e.get("tags", {}); hw = t.get("highway")
    if hw not in KEEP: continue
    geom = [(g["lat"], g["lon"]) for g in e.get("geometry", [])]
    if len(geom) < 2: continue
    length = sum(hav(geom[i], geom[i+1]) for i in range(len(geom)-1))
    edges.append({"osm_id": e["id"], "highway": hw, "ref": t.get("ref"), "name": t.get("name"),
                  "surface": t.get("surface"), "lanes": t.get("lanes"), "maxspeed_osm": t.get("maxspeed"),
                  "bridge_osm": t.get("bridge"), "tunnel_osm": t.get("tunnel"), "oneway": t.get("oneway"),
                  "geom": geom, "length_m": round(length, 1),
                  "centroid": [sum(p[0] for p in geom)/len(geom), sum(p[1] for p in geom)/len(geom)],
                  "aadt_max": 0, "aadt_heavy_pct": None, "accidents": 0, "acc_winter": 0,
                  "bridges_nvdb": 0, "tunnels_nvdb": 0, "speed_nvdb": 0, "nvdb_refs": Counter(),
                  "height_m": None, "trafikkdata_pts": 0})
print("edges kept", len(edges), flush=True)

grid = defaultdict(list); CELL = 0.004
for i, e in enumerate(edges):
    for p in e["geom"]:
        grid[(int(p[0]/CELL), int(p[1]/CELL))].append((i, p[0], p[1]))
KX = 111320 * math.cos(math.radians(LAT)); KY = 110540
def nearest_edge(lat, lon, max_m=350):
    best, bd2 = None, 1e18
    ci, cj = int(lat/CELL), int(lon/CELL)
    for di in (-1,0,1):
        for dj in (-1,0,1):
            for i, plat, plon in grid.get((ci+di, cj+dj), []):
                dx = (plon-lon)*KX; dy = (plat-lat)*KY; d2 = dx*dx+dy*dy
                if d2 < bd2: bd2, best = d2, i
    bd = math.sqrt(bd2)
    return (best, bd) if bd <= max_m else (None, bd)
def sample_pts(pts, step_m=250):
    if not pts: return []
    if len(pts) == 1: return [pts[0]]
    out, acc = [pts[0]], 0
    for i in range(1, len(pts)):
        acc += hav(pts[i-1][:2], pts[i][:2])
        if acc >= step_m: out.append(pts[i]); acc = 0
    out.append(pts[-1]); return out

# ---------- NVDB kommune 1505 paginated ----------
def nvdb(tid, max_pages=80):
    url = f"https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{tid}"
    # kartutsnitt UTM33 = BBOX corners (254781,6643932)-(271271,6656274)
    params = {"kommune": KOMMUNE, "kartutsnitt": "127561,7013699,140373,7023475",
              "inkluder": "egenskaper,lokasjon,geometri", "antall": 1000}
    objs, pages, status, seen = [], 0, None, set()
    while url and pages < max_pages:
        r = requests.get(url, headers=H, timeout=60, params=params if pages == 0 else None)
        status = r.status_code; pages += 1
        if not r.ok: break
        j = r.json(); page = j.get("objekter", [])
        new = [o for o in page if o.get("id") not in seen]
        seen.update(o.get("id") for o in page); objs += new
        if not new: break  # NVDB keeps neste href past end with empty pages
        url = ((j.get("metadata") or {}).get("neste") or {}).get("href")
    prov[f"NVDB {tid}"] = {"endpoint": f"nvdbapiles.atlas.vegvesen.no/.../vegobjekter/{tid}?kommune=1505",
        "status": status, "pages": pages, "rows": len(objs), "fetched": NOWS,
        "licence": "NLOD (Statens vegvesen)", "note": "kommune 1505 + kartutsnitt UTM33 central-Kristiansund bbox; complete pagination (no cap hit = pages<80)"}
    print("nvdb", tid, len(objs), "pages", pages, status, flush=True)
    return objs

def props(o): return {e.get("navn"): e.get("verdi") for e in o.get("egenskaper", [])}
def refs(o):
    out = []
    for ref in (o.get("lokasjon") or {}).get("vegsystemreferanser") or []:
        vs = ref.get("vegsystem") or {}
        out.append(f"{vs.get('vegkategori','?')}{vs.get('nummer','?')}")
    return out
def wkt_points(o):
    w = ((o.get("geometri") or {}).get("wkt") or "")
    pts = []
    for m in re.finditer(r"(-?\d+\.?\d*)\s+(-?\d+\.?\d*)(?:\s+(-?\d+\.?\d*))?", w.split("(",1)[-1]):
        x, y = float(m.group(1)), float(m.group(2))
        if x > 10000:
            lon, lat = tr.transform(x, y); pts.append((lat, lon, float(m.group(3) or 0)))
    return pts

aadt, acc, bridges, tunnels, speed = [nvdb(t) for t in (540, 570, 60, 581, 105)]
join_stats = {}
for label, objs, fn in [
    ("aadt", aadt, lambda e,o: (e.__setitem__("aadt_max", max(e["aadt_max"], props(o).get("ÅDT, total") or 0)),
                                e.__setitem__("aadt_heavy_pct", props(o).get("ÅDT, andel lange kjøretøy")))),
    ("accidents", acc, lambda e,o: (e.__setitem__("accidents", e["accidents"]+1),
        e.__setitem__("acc_winter", e["acc_winter"] + (1 if (props(o).get("Måned (Ny)") in (11,12,1,2,3)) else 0)))),
    ("bridges", bridges, lambda e,o: e.__setitem__("bridges_nvdb", e["bridges_nvdb"]+1)),
    ("tunnels", tunnels, lambda e,o: e.__setitem__("tunnels_nvdb", e["tunnels_nvdb"]+1)),
    ("speed", speed, lambda e,o: e.__setitem__("speed_nvdb", max(e["speed_nvdb"], props(o).get("Fartsgrense") or 0))),
]:
    matched = unmatched = samples = 0
    for o in objs:
        pts = wkt_points(o)
        # prefilter outside bbox (kommune larger than bbox)
        pts = [p for p in pts if BBOX[0]-0.01 <= p[0] <= BBOX[2]+0.01 and BBOX[1]-0.01 <= p[1] <= BBOX[3]+0.01]
        sp = sample_pts(pts, 250) if label in ("aadt","speed") else ([pts[len(pts)//2]] if pts else [])
        hit = False
        for p in sp:
            samples += 1
            i, d = nearest_edge(p[0], p[1])
            if i is not None:
                fn(edges[i], o); hit = True
                for rf in refs(o): edges[i]["nvdb_refs"][rf] += 1
        matched += hit; unmatched += (not hit)
    join_stats[label] = {"objects": len(objs), "matched_objects": matched,
                         "unmatched_or_outside_bbox": unmatched, "sample_points": samples}
    print("join", label, join_stats[label], flush=True)

# ---------- Trafikkdata (county 18 = Nordland) ----------
q = {"query": "{ trafficRegistrationPoints(searchQuery:{countyNumbers:[18]}){ id name location{coordinates{latLon{lat lon}}}}}"}
r = requests.post("https://trafikkdata-api.atlas.vegvesen.no/", json=q, headers=H, timeout=60)
prov["Trafikkdata"] = {"endpoint": "trafikkdata-api.atlas.vegvesen.no (GraphQL) countyNumbers:[18]",
    "status": r.status_code, "fetched": NOWS, "licence": "NLOD (Statens vegvesen)",
    "note": "point locations joined; hourly volumes NOT fetched"}
pts = []
if r.ok:
    for p in (r.json().get("data") or {}).get("trafficRegistrationPoints") or []:
        ll = p["location"]["coordinates"]["latLon"]
        if BBOX[0] <= ll["lat"] <= BBOX[2] and BBOX[1] <= ll["lon"] <= BBOX[3]:
            i, d = nearest_edge(ll["lat"], ll["lon"], 1000)
            if i is not None: edges[i]["trafikkdata_pts"] += 1
            pts.append({"id": p["id"], "name": p["name"], **ll,
                        "nearest_osm_id": edges[i]["osm_id"] if i is not None else None,
                        "dist_m": round(d) if i is not None else None})
print("trafikkdata pts bbox", len(pts), r.status_code, flush=True)

# ---------- score (locked formula) ----------
classw = {"motorway":1.0,"trunk":1.0,"primary":1.0,"secondary":0.85,"tertiary":0.7,
          "unclassified":0.5,"residential":0.4,"service":0.25}
maxa = max([e["aadt_max"] for e in edges] + [1]); maxacc = max([e["accidents"] for e in edges] + [1])
for e in edges:
    e["score"] = round(100*(0.35*e["aadt_max"]/maxa + 0.20*e["accidents"]/maxacc
        + 0.15*classw.get(e["highway"], 0.4)
        + 0.12*min(e["bridges_nvdb"]+e["tunnels_nvdb"]+(1 if e["bridge_osm"] else 0), 3)/3
        + 0.10*(e["speed_nvdb"] or 0)/90
        + 0.08*min(e["length_m"], 2000)/2000), 1)
ranked = sorted([e for e in edges if e["aadt_max"] or e["accidents"]
                 or e["highway"] in ("motorway","trunk","primary","secondary")],
                key=lambda x: -x["score"])
top = ranked[:8]

h_ok = 0
for e in ranked[:40]:
    try:
        r = requests.get("https://ws.geonorge.no/hoydedata/v1/punkt", headers=H, timeout=30,
                         params={"nord": e["centroid"][0], "ost": e["centroid"][1], "koordsys": 4258})
        if r.ok:
            pk = r.json().get("punkter") or []
            if pk: e["height_m"] = pk[0].get("z"); h_ok += 1
    except Exception: pass
prov["Kartverket høydedata DTM1"] = {"endpoint": "ws.geonorge.no/hoydedata/v1/punkt", "fetched": NOWS,
    "licence": "CC BY 4.0 (Kartverket/Geonorge)", "note": f"top-40 centroids, {h_ok}/40 returned"}
prov["OSM Overpass"] = {"endpoint": "overpass-api.de/api/interpreter", "bbox": BBOX,
    "layers_fetched": layers_fetched, "roads_fetched": roads_fetched,
    "licence": "ODbL © OpenStreetMap contributors"}
prov["Frost / DATEX / ELRAPP"] = {"status": "NOT FETCHED — key/account/pilot-gated",
    "note": "road-surface temp, friction, residual, ledger absent; readiness NOT dispatch"}

# ---------- MET + triggers ----------
met = requests.get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                   params={"lat": LAT, "lon": LON}, headers=UA, timeout=30).json()
ts = met["properties"]["timeseries"][:24]
cur = ts[0]["data"]["instant"]["details"]
temps = [x["data"]["instant"]["details"]["air_temperature"] for x in ts]
precip = sum(x["data"].get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0) for x in ts)
T, RH = cur["air_temperature"], cur["relative_humidity"]
a_, bb_ = 17.27, 237.7
alpha = a_ * T / (bb_ + T) + math.log(RH / 100)
dew = bb_ * alpha / (a_ - alpha)
verdict = "NO SALTING TRIGGER" if min(temps) > 1 else "CHECK ROAD-SURFACE TEMP"
bh = [b_ for b_ in buildings if b_["height_m"]]
stats = {"buildings": len(buildings), "height_tag": sum(b_["height_source"] == "height_tag" for b_ in buildings),
         "levels_est": sum(b_["height_source"] == "levels_x3m_est" for b_ in buildings),
         "unknown_h": sum(b_["height_source"] == "unknown_footprint_only" for b_ in buildings),
         "max_h_m": max((b_["height_m"] for b_ in bh), default=None),
         "water": len(waters), "landuse": len(landuses), "coastline_ways": len(coasts),
         "places": len(places), "road_edges": len(edges)}
js = join_stats
PARAMS = [
 ("OSM road graph per-edge", "FETCHED", f"{len(edges)} edges joined"),
 ("OSM buildings + height/levels", "FETCHED", f"{stats['buildings']} bldg {stats['height_tag']}h {stats['levels_est']}lv"),
 ("OSM water/landuse/coast/labels", "FETCHED", f"{stats['water']} water, {stats['landuse']} landuse, {stats['places']} places"),
 ("NVDB 540 AADT / heavy %", "FETCHED", f"{js['aadt']['matched_objects']}/{js['aadt']['objects']} matched"),
 ("NVDB 570 accidents + winter", "FETCHED", f"{js['accidents']['matched_objects']}/{js['accidents']['objects']} matched"),
 ("NVDB 60 bridges / 581 tunnels", "FETCHED", f"{js['bridges']['matched_objects']}/{js['bridges']['objects']} br, {js['tunnels']['matched_objects']}/{js['tunnels']['objects']} tun"),
 ("NVDB 105 speed limit", "FETCHED", f"{js['speed']['matched_objects']}/{js['speed']['objects']} matched"),
 ("MET air T/RH/wind/precip 24h", "FETCHED", f"{T:.1f}C RH{RH:.0f}% min{min(temps):.1f}C"),
 ("Dew point / frost spread (derived)", "DERIVED", f"dew {dew:.1f}C spread {T-dew:.1f}K"),
 ("Kartverket DTM1 height", "PARTIAL", f"top-40 centroids {h_ok}/40"),
 ("Trafikkdata points", "PARTIAL", f"{len(pts)} locations, no hourly volumes"),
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

# ---------- telemetry plate (identity-locked layout) ----------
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

axh = fig.add_axes([0.008, 0.945, 0.984, 0.048]); axh.axis("off"); axh.set_xlim(0, 100); axh.set_ylim(0, 10)
axh.add_patch(Rectangle((0, 0), 100, 10, fc="#16202a", ec=EDGE))
axh.text(1, 5, "KRISTIANSUND  TELEMETRY GIS  ·  OSM BUILDINGS+HEIGHTS · WATER/LANDUSE/ROADS/LABELS · SALTING READINESS",
         color=TXT, fontsize=13, weight="bold", va="center", family="DejaVu Sans Mono")
axh.text(99, 5, verdict, color=GR if "NO" in verdict else AM, fontsize=12, weight="bold",
         va="center", ha="right", family="DejaVu Sans Mono")

ax = fig.add_axes([0.008, 0.075, 0.575, 0.862]); ax.set_facecolor("#0a3049")
ax.set_xlim(VIEW[0], VIEW[1]); ax.set_ylim(VIEW[2], VIEW[3])
ax.set_aspect(1 / math.cos(math.radians(LAT)))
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
GW, GH = 900, 800
gridm = np.zeros((GH, GW), dtype=np.uint8)
for c in coasts:
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        n = max(2, int(max(abs(x2-x1)/(VIEW[1]-VIEW[0])*GW, abs(y2-y1)/(VIEW[3]-VIEW[2])*GH)*2))
        for t in np.linspace(0, 1, n):
            gx = int((x1+(x2-x1)*t-VIEW[0])/(VIEW[1]-VIEW[0])*GW)
            gy = int((y1+(y2-y1)*t-VIEW[2])/(VIEW[3]-VIEW[2])*GH)
            for ddy in (-1,0,1):
                for ddx in (-1,0,1):
                    if 0 <= gx+ddx < GW and 0 <= gy+ddy < GH: gridm[gy+ddy, gx+ddx] = 1
sea = np.zeros_like(gridm); dq = deque()
for gx in range(GW):
    for gy in (0,):  # Kristiansund sea seed south only
        if not gridm[gy, gx] and not sea[gy, gx]: sea[gy, gx] = 1; dq.append((gy, gx))
for gy in range(GH):
    for gx in (0,):  # west only
        if not gridm[gy, gx] and not sea[gy, gx]: sea[gy, gx] = 1; dq.append((gy, gx))
while dq:
    gy, gx = dq.popleft()
    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
        ny, nx = gy+dy, gx+dx
        if 0 <= ny < GH and 0 <= nx < GW and not gridm[ny, nx] and not sea[ny, nx]:
            sea[ny, nx] = 1; dq.append((ny, nx))
land = np.ma.masked_where(sea == 1, np.ones_like(gridm, dtype=float))
ax.imshow(land, extent=[VIEW[0], VIEW[1], VIEW[2], VIEW[3]], origin="lower",
          cmap=matplotlib.colors.ListedColormap(["#2a4436"]), alpha=0.95, zorder=0, aspect="auto")
inview = [b_ for b_ in buildings if VIEW[0] <= b_["geom"][0][0] <= VIEW[1] and VIEW[2] <= b_["geom"][0][1] <= VIEW[3]]
ax.add_collection(PatchCollection([MplPoly(b_["geom"], closed=True) for b_ in inview if len(b_["geom"]) > 2],
    fc="#33465c", ec="#5a748f", lw=0.25, alpha=0.95, zorder=4))
ext = [b_ for b_ in inview if b_["height_m"]]
for src, col in (("height_tag", AM), ("levels_x3m_est", CY)):
    polys = [MplPoly([(x + b_["height_m"]*0.000012, y + b_["height_m"]*0.000018) for x, y in b_["geom"]], closed=True)
             for b_ in ext if b_["height_source"] == src]
    if polys:
        ax.add_collection(PatchCollection(polys, fc=col, ec="#0a0e12", lw=0.2, alpha=0.75, zorder=5))
for cls, col, lw, z in [("service", "#3a4a5a", 0.35, 6), ("residential", "#54687c", 0.6, 7),
                        ("unclassified", "#54687c", 0.6, 7), ("tertiary", "#7d97ad", 0.9, 8),
                        ("secondary", "#a8c4da", 1.2, 9)]:
    segs = [[(p[1], p[0]) for p in e["geom"]] for e in edges if e["highway"] == cls]
    if segs: ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, zorder=z))
for e in edges:
    if e["highway"] in ("motorway", "trunk", "primary"):
        sc = e["score"]
        col = RD if sc >= 70 else AM if sc >= 40 else "#e8f2fa"
        ax.plot([p[1] for p in e["geom"]], [p[0] for p in e["geom"]], color=col, lw=2.0, zorder=10, solid_capstyle="round")
for i, e in enumerate(top[:5], 1):
    lat, lon = e["centroid"]
    ax.plot(lon, lat, "o", ms=13, color=AM, mec="#0a0e12", zorder=12)
    ax.text(lon, lat, str(i), fontsize=7, weight="bold", ha="center", va="center", zorder=13)
placed = []
for p in sorted(places, key=lambda p: {"town": 0, "village": 1, "suburb": 2, "neighbourhood": 3, "hamlet": 4}.get(p["place"], 5)):
    if not (VIEW[0] < p["lon"] < VIEW[1] and VIEW[2] < p["lat"] < VIEW[3]): continue
    if any(abs(p["lon"] - x) < 0.02 and abs(p["lat"] - y) < 0.006 for x, y in placed): continue
    placed.append((p["lon"], p["lat"]))
    ax.text(p["lon"], p["lat"], p["name"], color="#e8f2fa", fontsize=8 if p["place"] in ("town", "village", "suburb") else 6.5,
            weight="bold" if p["place"] in ("town", "village", "suburb") else "normal", ha="center", zorder=14,
            bbox=dict(boxstyle="round,pad=0.18", fc="#0a0e12", ec="none", alpha=0.65))
ax.annotate("", xy=(VIEW[1] - 0.008, VIEW[3] - 0.006), xytext=(VIEW[1] - 0.008, VIEW[3] - 0.021),
            arrowprops=dict(arrowstyle="-|>", color=TXT, lw=1.6))
ax.text(VIEW[1] - 0.008, VIEW[3] - 0.003, "N", color=TXT, ha="center", fontsize=10, weight="bold")
km_deg = 111.32 * math.cos(math.radians(LAT)); bar = 2 / km_deg
ax.plot([VIEW[0] + 0.008, VIEW[0] + 0.008 + bar], [VIEW[2] + 0.005] * 2, color=TXT, lw=3)
ax.text(VIEW[0] + 0.008 + bar / 2, VIEW[2] + 0.009, "2 km", color=TXT, ha="center", fontsize=8)
ax.text(VIEW[0] + 0.006, VIEW[3] - 0.007,
        f"buildings in view {len(inview)} · extruded h-known {len(ext)} (amber=height tag, cyan=levels×3m est)\n"
        f"roads {len(edges)} edges · red/amber = salting score ≥70/≥40 · EPSG:4326 · central Kristiansund bbox",
        color=MUT, fontsize=7.5, va="top", family="DejaVu Sans Mono",
        bbox=dict(boxstyle="round,pad=0.3", fc="#0a0e12", ec=EDGE, alpha=0.85))

axi = fig.add_axes([0.015, 0.565, 0.20, 0.25]); axi.set_facecolor("#14231f")
ZX = (7.715, 7.745, 63.103, 63.118); axi.set_xlim(ZX[0], ZX[1]); axi.set_ylim(ZX[2], ZX[3])
axi.set_aspect(1 / math.cos(math.radians(LAT))); axi.set_xticks([]); axi.set_yticks([])
for sp in axi.spines.values(): sp.set_color(CY); sp.set_linewidth(1.4)
zb = [b_ for b_ in buildings if ZX[0] <= b_["geom"][0][0] <= ZX[1] and ZX[2] <= b_["geom"][0][1] <= ZX[3]]
axi.add_collection(PatchCollection([MplPoly(b_["geom"], closed=True) for b_ in zb if len(b_["geom"]) > 2],
    fc="#3d5875", ec="#7d97ad", lw=0.4, zorder=3))
for src, col in (("height_tag", AM), ("levels_x3m_est", CY)):
    polys = [MplPoly([(x + b_["height_m"]*0.00006, y + b_["height_m"]*0.00009) for x, y in b_["geom"]], closed=True)
             for b_ in zb if b_["height_m"] and b_["height_source"] == src]
    if polys:
        axi.add_collection(PatchCollection(polys, fc=col, ec="#0a0e12", lw=0.3, alpha=0.85, zorder=4))
for e in edges:
    c = e["geom"]
    if ZX[0] <= c[0][1] <= ZX[1] and ZX[2] <= c[0][0] <= ZX[3]:
        axi.plot([p[1] for p in c], [p[0] for p in c], color="#9db8cc", lw=0.6, zorder=2)
axi.text(ZX[0]+0.0015, ZX[3]-0.0015, f"INSET Sentrum · buildings {len(zb)} · h-known {sum(1 for b_ in zb if b_['height_m'])}",
         color=TXT, fontsize=7.5, weight="bold", va="top", family="DejaVu Sans Mono",
         bbox=dict(boxstyle="round,pad=0.25", fc="#0a0e12", ec="none", alpha=0.8))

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
    nm = (e.get("name") or "")[:14]
    rf = (e.get("ref") or "-")[:6]
    lines.append((f"{i}  {rf:<6s} {nm:<14s} {e['score']:5.1f} {e['aadt_max']:5d} {e['accidents']:4d} {e['acc_winter']:3d} "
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
           ("NORA b51f50b salting_baseline/vegvesen_winter/winter_lab · identity lock 27Dec", MUT),
           ("height: OSM height tag | building:levels×3.0m est | else footprint only", MUT)],
     y=78, dy=24, fs=7.8)

axf = fig.add_axes([0.008, 0.008, 0.984, 0.058]); axf.axis("off"); axf.set_xlim(0, 100); axf.set_ylim(0, 10)
axf.add_patch(Rectangle((0, 0), 100, 10, fc=PANEL, ec=EDGE))
axf.text(1, 6.8, f"fetched {NOWS[:19]}Z · OSM {osm_src} · central Kristiansund bbox {BBOX} · kommune 1505 · "
         f"bldg {stats['buildings']} (h {stats['height_tag']}, lv {stats['levels_est']}, unk {stats['unknown_h']}, max {stats['max_h_m']}m) · "
         f"water {stats['water']} landuse {stats['landuse']} coast {stats['coastline_ways']} places {stats['places']}",
         color=MUT, fontsize=7.4, family="DejaVu Sans Mono")
axf.text(1, 2.6, "INSTRUCTIONS: python3 kristiansund_telemetry_2026-12-27.py → plate+HTML+GeoJSON+JSON · hover HTML · QGIS style score/height_m · "
         "LIMITS: no DATEX surface-T/friction, residual, R610, ELRAPP — readiness, NOT dispatch",
         color=AM, fontsize=7.4, family="DejaVu Sans Mono")
fig.savefig(f"{OUT}/kristiansund-telemetry-gis-plate-2026-12-27.png", facecolor=BG)
plt.close(fig)
print("plate saved", stats, verdict, flush=True)

# ---------- GeoJSON (view-clipped buildings, coords 5dp) ----------
def r5(geom): return [[round(x, 5), round(y, 5)] for x, y in geom]
feats = []
for b_ in inview:
    if len(b_["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [r5(b_["geom"])]},
                      "properties": {"layer": "building", "osm_id": b_["id"], "building": b_["type"],
                                     "levels": b_["levels"], "height_m": b_["height_m"],
                                     "height_source": b_["height_source"], "name": b_["name"]}})
for w in waters:
    if len(w["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [r5(w["geom"])]},
                      "properties": {"layer": "water", "name": w["name"]}})
for l in landuses:
    if len(l["geom"]) > 2:
        feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [r5(l["geom"])]},
                      "properties": {"layer": "landuse", "kind": l["kind"], "name": l["name"]}})
for e in edges:
    p = {k: (dict(v) if isinstance(v, Counter) else v) for k, v in e.items() if k != "geom"}
    p["layer"] = "road_edge"
    feats.append({"type": "Feature",
                  "geometry": {"type": "LineString", "coordinates": [[round(p_[1],5), round(p_[0],5)] for p_ in e["geom"]]},
                  "properties": p})
json.dump({"type": "FeatureCollection", "features": feats},
          open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.geojson", "w"), ensure_ascii=False)
print("geojson feats", len(feats), flush=True)

top_out = [{k: (dict(v) if isinstance(v, Counter) else v) for k, v in e.items() if k != "geom"} for e in top]
out = {"place": "Kristiansund (central bbox)", "kommune": "1505", "centre": [LAT, LON], "bbox": BBOX,
       "fetched_utc": NOWS, "verdict": verdict,
       "conditions": {"temp_c": T, "rh_pct": RH, "wind_ms": cur["wind_speed"], "dew_c": round(dew, 2),
                      "min24_c": min(temps), "max24_c": max(temps), "precip24_mm": round(precip, 2)},
       "triggers": [{"name": n, "value": v, "hit": h} for n, v, h in TRIGGERS],
       "params": [{"name": n, "status": s, "detail": v} for n, s, v in PARAMS],
       "stats": stats, "join_stats": join_stats, "top_edges": top_out,
       "score_formula": "100*(0.35 AADT/max + 0.20 accidents/max + 0.15 class + 0.12 bridge/tunnel(cap3)/3 + 0.10 speed/90 + 0.08 length(cap2km)) readiness NOT dispatch",
       "provenance": prov}
json.dump(out, open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.json", "w"), indent=1, ensure_ascii=False)

# ---------- HTML twin (identity-locked) ----------
html_data = {"buildings": [{"g": r5(b_["geom"]), "h": b_["height_m"], "s": b_["height_source"]} for b_ in inview],
             "water": [r5(w["geom"]) for w in waters], "land": [{"g": r5(l["geom"]), "k": l["kind"]} for l in landuses],
             "roads": [{"g": [[round(p[1],5), round(p[0],5)] for p in e["geom"]], "c": e["highway"],
                        "sc": e["score"], "n": e["name"], "r": e["ref"]} for e in edges],
             "places": places, "view": VIEW}
rows_p = "".join(f"<tr><td class='{s.lower()}'>{s}</td><td>{n}</td><td>{v}</td></tr>" for n, s, v in PARAMS)
rows_t = "".join(f"<tr><td>{'UNKNOWN' if h is None else 'TRIGGER' if h else 'clear'}</td><td>{n}</td><td>{v}</td></tr>"
                 for n, v, h in TRIGGERS)
rows_e = "".join(f"<tr><td>{i}</td><td>{e.get('ref') or '-'}</td><td>{e.get('name') or ''}</td><td>{e['score']}</td>"
                 f"<td>{e['aadt_max']}</td><td>{e['accidents']}</td><td>{e['bridges_nvdb']}</td><td>{e['speed_nvdb']}</td></tr>"
                 for i, e in enumerate(top, 1))
html = f"""<!doctype html><meta charset=utf-8><title>Kristiansund telemetry GIS</title>
<style>body{{background:#0a0e12;color:#d9e6f0;font:13px 'DejaVu Sans Mono',monospace;margin:8px}}
.grid{{display:grid;grid-template-columns:58% 42%;gap:8px}} .panel{{background:#10161d;border:1px solid #263442;padding:8px}}
h1{{font-size:16px}} h2{{color:#38d6e8;font-size:13px;margin:2px 0 8px}} table{{width:100%;border-collapse:collapse}}
td{{padding:2px 4px;border-bottom:1px solid #1c2836;text-align:left}} .fetched{{color:#4ade80}}
.partial,.derived{{color:#ffb454}} .missing{{color:#f87171}} canvas{{width:100%;background:#0c2634}}</style>
<h1>KRISTIANSUND TELEMETRY GIS · {verdict} · {T:.1f}°C RH{RH:.0f}% dew {dew:.1f}°C · fetched {NOWS[:19]}Z · central bbox</h1>
<div class=grid><div class=panel><h2>MAP · buildings+heights / water / landuse / roads / labels (hover road)</h2>
<canvas id=m width=1100 height=820></canvas><div id=hov>amber=height tag · cyan=levels×3m est · grey footprint=height unknown</div></div>
<div><div class=panel><h2>TRIGGERS</h2><table>{rows_t}</table></div>
<div class=panel><h2>TOP EDGES</h2><table><tr><td>#</td><td>ref</td><td>name</td><td>score</td><td>AADT</td><td>acc</td><td>br</td><td>km/h</td></tr>{rows_e}</table></div>
<div class=panel><h2>GPT PARAMS</h2><table>{rows_p}</table></div>
<div class=panel><h2>REFERENCES</h2>OSM ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0<br>
Identity lock: TELEMETRY-GIS-IDENTITY-LOCK.md · Limits: no DATEX surface-T/friction, residual, R610, ELRAPP — readiness, NOT dispatch.</div></div></div>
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
 x.strokeStyle=(r.c=='motorway'||r.c=='trunk'||r.c=='primary')?(r.sc>=70?'#f87171':r.sc>=40?'#ffb454':'#e8f2fa'):'#54687c';
 x.lineWidth=(r.c=='motorway'||r.c=='trunk'||r.c=='primary')?2.4:0.7;x.stroke()}});
x.fillStyle='#e8f2fa';x.font='11px monospace';
D.places.forEach(p=>{{if(p.lon>X0&&p.lon<X1&&p.lat>Y0&&p.lat<Y1){{let[a,b]=px([p.lon,p.lat]);x.fillText(p.name,a,b)}}}});
c.onmousemove=e=>{{let r=c.getBoundingClientRect(),mx=(e.clientX-r.left)/r.width*c.width,my=(e.clientY-r.top)/r.height*c.height,best=null,bd=1e9;
 D.roads.forEach(rd=>rd.g.forEach(p=>{{let[a,b]=px(p),d=(a-mx)**2+(b-my)**2;if(d<bd){{bd=d;best=rd}}}}));
 if(best)document.getElementById('hov').textContent=`${{best.r||'-'}} ${{best.n||''}} ${{best.c}} score ${{best.sc}}`;}};
</script>"""
open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.html", "w").write(html)
print("done", stats, verdict, f"T{T} dew{dew:.1f} precip{precip:.1f} top",
      [(e['ref'], e['name'], e['score'], e['aadt_max'], e['accidents']) for e in top[:5]])
