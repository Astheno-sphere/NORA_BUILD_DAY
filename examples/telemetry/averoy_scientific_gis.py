#!/usr/bin/env python3
"""Averoy scientific GIS salting-readiness plate.
Live keyless fetches, OSM per-edge join, provenance on screen.
NOT dispatch: no DATEX road-surface temp/friction/residual/manual floor.
Run: ~/workspace/venvs/venv-geo/bin/python averoy_scientific_gis_2026-12-27.py
"""
import json, os, math, datetime, re, html
from collections import defaultdict, Counter
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
from pyproj import Transformer

OUT = os.path.expanduser("~/workspace/goals/nora-problem-solving-day-oslo/files")
H = {"X-Client": "nbd-nora-build-day",
     "User-Agent": "NORA_BUILD_DAY research (github.com/Astheno-sphere/NORA_BUILD_DAY)"}
NOW = datetime.datetime.now(datetime.timezone.utc)
NOWS = NOW.isoformat()
KOMMUNE, LAT, LON = 1554, 63.05323, 7.63192
BBOX = (62.98, 7.35, 63.20, 7.82)  # S,W,N,E Averoy + approaches
prov = {}
tr = Transformer.from_crs(25833, 4326, always_xy=True)

def get(url, **kw):
    r = requests.get(url, headers=H, timeout=60, **kw); return r

# ---------- NVDB paginated ----------
def nvdb(tid):
    url = f"https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{tid}"
    params = {"kommune": KOMMUNE, "inkluder": "egenskaper,lokasjon,geometri", "antall": 1000}
    objs, pages, status = [], 0, None
    while url and pages < 10:
        r = get(url, params=params if pages == 0 else None)
        status = r.status_code; pages += 1
        if not r.ok: break
        j = r.json(); objs += j.get("objekter", [])
        url = ((j.get("metadata") or {}).get("neste") or {}).get("href")
    prov[f"NVDB {tid}"] = {"endpoint": f"nvdbapiles.atlas.vegvesen.no/.../vegobjekter/{tid}?kommune=1554",
                           "status": status, "pages": pages, "rows": len(objs), "fetched": NOWS,
                           "licence": "NLOD (Statens vegvesen)"}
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
        if x > 10000:  # UTM33
            lon, lat = tr.transform(x, y); pts.append((lat, lon, float(m.group(3) or 0)))
    return pts

# ---------- OSM ----------
query = f'[out:json][timeout:90];way["highway"]({BBOX[0]},{BBOX[1]},{BBOX[2]},{BBOX[3]});out geom;'
r = requests.post("https://overpass-api.de/api/interpreter", data={"data": query}, headers=H, timeout=120)
osm_status = r.status_code
elements = r.json().get("elements", []) if r.ok else []
prov["OSM Overpass"] = {"endpoint": "overpass-api.de/api/interpreter", "status": osm_status,
                        "bbox": BBOX, "ways_raw": len(elements), "fetched": NOWS, "licence": "ODbL © OpenStreetMap contributors"}

def hav(a, b):
    R = 6371000; p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = math.radians(b[0]-a[0]), math.radians(b[1]-a[1])
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

KEEP = {"motorway","trunk","primary","secondary","tertiary","unclassified","residential",
        "living_street","service","road","primary_link","secondary_link","tertiary_link"}
edges = []
for e in elements:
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
print("OSM edges kept", len(edges), "raw", len(elements))

# spatial grid on vertices
grid = defaultdict(list); CELL = 0.01
for i, e in enumerate(edges):
    for p in e["geom"]:
        grid[(int(p[0]/CELL), int(p[1]/CELL))].append(i)
def nearest_edge(lat, lon, max_m=350):
    best, bd = None, 1e18
    ci, cj = int(lat/CELL), int(lon/CELL)
    cand = set()
    for di in (-1,0,1):
        for dj in (-1,0,1): cand.update(grid.get((ci+di, cj+dj), []))
    for i in cand:
        for p in edges[i]["geom"]:
            d = hav((lat, lon), p)
            if d < bd: bd, best = d, i
    return (best, bd) if bd <= max_m else (None, bd)
def sample_pts(pts, step_m=250):
    if not pts: return []
    if len(pts) == 1: return [pts[0]]
    out, acc = [pts[0]], 0
    for i in range(1, len(pts)):
        acc += hav(pts[i-1][:2], pts[i][:2])
        if acc >= step_m: out.append(pts[i]); acc = 0
    out.append(pts[-1]); return out

# ---------- NVDB joins ----------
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
        sp = sample_pts(pts, 250) if label in ("aadt","speed") else ([pts[len(pts)//2]] if pts else [])
        hit = False
        for p in sp:
            samples += 1
            i, d = nearest_edge(p[0], p[1])
            if i is not None:
                fn(edges[i], o); hit = True
                for rf in refs(o): edges[i]["nvdb_refs"][rf] += 1
        matched += hit; unmatched += (not hit)
    join_stats[label] = {"objects": len(objs), "matched_objects": matched, "unmatched": unmatched, "sample_points": samples}
print("joins", join_stats)

# ---------- MET ----------
r = get("https://api.met.no/weatherapi/locationforecast/2.0/compact", params={"lat": LAT, "lon": LON})
prov["MET locationforecast"] = {"endpoint": "api.met.no/weatherapi/locationforecast/2.0/compact?lat=63.05323&lon=7.63192",
                                "status": r.status_code, "fetched": NOWS, "licence": "CC BY 4.0 (MET Norway)"}
met = []
if r.ok:
    for e in r.json()["properties"]["timeseries"][:24]:
        d = e["data"]["instant"]["details"]; n = e["data"].get("next_1_hours") or {}
        met.append({"time": e["time"], "temp": d.get("air_temperature"), "wind": d.get("wind_speed"),
                    "humidity": d.get("relative_humidity"), "pressure": d.get("air_pressure_at_sea_level"),
                    "precip": (n.get("details") or {}).get("precipitation_amount"),
                    "symbol": (n.get("summary") or {}).get("symbol_code")})
temps = [m["temp"] for m in met if m["temp"] is not None]
verdict = "NO SALTING TRIGGER" if temps and min(temps) > 1 else ("WATCH — possible trigger" if temps else "UNKNOWN")

# ---------- Trafikkdata ----------
q = {"query": "{ trafficRegistrationPoints(searchQuery:{countyNumbers:[15]}){ id name location{coordinates{latLon{lat lon}}}}}"}
r = requests.post("https://trafikkdata-api.atlas.vegvesen.no/", json=q, headers=H, timeout=60)
prov["Trafikkdata"] = {"endpoint": "trafikkdata-api.atlas.vegvesen.no (GraphQL)", "status": r.status_code,
                       "fetched": NOWS, "licence": "NLOD (Statens vegvesen)", "note": "point locations joined; hourly volumes NOT fetched"}
pts = []
if r.ok:
    for p in r.json()["data"]["trafficRegistrationPoints"]:
        ll = p["location"]["coordinates"]["latLon"]
        if BBOX[0] <= ll["lat"] <= BBOX[2] and BBOX[1] <= ll["lon"] <= BBOX[3]:
            i, d = nearest_edge(ll["lat"], ll["lon"], 1000)
            if i is not None: edges[i]["trafikkdata_pts"] += 1
            pts.append({"id": p["id"], "name": p["name"], **ll, "nearest_osm_id": edges[i]["osm_id"] if i is not None else None,
                        "dist_m": round(d) if i is not None else None})

# ---------- score (readiness, explicit weights) ----------
classw = {"primary":1.0,"secondary":0.85,"tertiary":0.7,"unclassified":0.5,"residential":0.4,"service":0.25}
maxa = max([e["aadt_max"] for e in edges] + [1]); maxacc = max([e["accidents"] for e in edges] + [1])
for e in edges:
    e["score"] = round(100*(0.35*e["aadt_max"]/maxa + 0.20*e["accidents"]/maxacc
        + 0.15*classw.get(e["highway"], 0.4)
        + 0.12*min(e["bridges_nvdb"]+e["tunnels_nvdb"]+(1 if e["bridge_osm"] else 0), 3)/3
        + 0.10*(e["speed_nvdb"] or 0)/90
        + 0.08*min(e["length_m"], 2000)/2000), 1)
ranked = sorted([e for e in edges if e["aadt_max"] or e["accidents"] or e["highway"] in ("primary","secondary")],
                key=lambda x: -x["score"])

# Kartverket heights for top 40 edges (per-edge altitude join, sampled)
h_ok = 0
for e in ranked[:40]:
    try:
        r = get("https://ws.geonorge.no/hoydedata/v1/punkt",
                params={"nord": e["centroid"][0], "ost": e["centroid"][1], "koordsys": 4258})
        if r.ok:
            pk = r.json().get("punkter") or []
            if pk: e["height_m"] = pk[0].get("z"); h_ok += 1
    except Exception: pass
prov["Kartverket høydedata DTM1"] = {"endpoint": "ws.geonorge.no/hoydedata/v1/punkt", "fetched": NOWS,
    "licence": "CC BY 4.0 (Kartverket/Geonorge)", "note": f"per-edge centroid height for top-40 ranked edges, {h_ok}/40 returned"}
prov["Frost / DATEX / ELRAPP"] = {"status": "NOT FETCHED — key/account/pilot-gated in this env",
    "note": "road-surface temp, friction, residual salt, event ledger absent; verdict is air-temp readiness, NOT dispatch"}

for e in edges: e["nvdb_refs"] = dict(e["nvdb_refs"])
top = ranked[:15]
summary = {"place": "Averøy", "kommune": KOMMUNE, "centre": [LAT, LON], "bbox": BBOX,
  "fetched_utc": NOWS, "verdict": verdict, "met_24h": met,
  "temp_range_24h": [min(temps), max(temps)] if temps else None,
  "counts": {"osm_edges_kept": len(edges), "osm_ways_raw": len(elements),
             "osm_geometry_nodes": sum(len(e["geom"]) for e in edges),
             "nvdb540": len(aadt), "nvdb570": len(acc), "nvdb60": len(bridges),
             "nvdb581": len(tunnels), "nvdb105": len(speed), "trafikkdata_pts_bbox": len(pts)},
  "join_stats": join_stats, "provenance": prov,
  "score_formula": "100*(0.35 AADT/max + 0.20 accidents/max + 0.15 highway-class + 0.12 bridge/tunnel(cap3) + 0.10 speed/90 + 0.08 length(cap2km)) — readiness order, NOT dispatch",
  "top_edges": [{k: v for k, v in e.items() if k != "geom"} for e in top],
  "trafikkdata": pts}
json.dump(summary, open(f"{OUT}/averoy-scientific-gis-2026-12-27.json", "w"), indent=1, ensure_ascii=False)
# GeoJSON all scored edges (simplified geom)
fc = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[p[1], p[0]] for p in e["geom"]]},
     "properties": {k: v for k, v in e.items() if k not in ("geom",)}} for e in edges]}
json.dump(fc, open(f"{OUT}/averoy-scientific-gis-2026-12-27.geojson", "w"), ensure_ascii=False)

# ---------- PLATE ----------
BG, PANEL, INK, MUT, ACC, CY, GR, RD = "#070b10", "#0d141c", "#e8eef4", "#93a5b8", "#e8a33d", "#57b6ff", "#3ddc97", "#ff6b6b"
fig = plt.figure(figsize=(20, 13), facecolor=BG)
gs = fig.add_gridspec(3, 3, width_ratios=[1.35, 1, 1], height_ratios=[1.25, 1, 0.85],
                      left=0.02, right=0.985, top=0.90, bottom=0.03, wspace=0.12, hspace=0.18)
fig.text(0.02, 0.965, "AVERØY — SCIENTIFIC GIS SALTING-READINESS  ·  OSM per-edge × NVDB × MET × Kartverket",
         color=INK, fontsize=19, weight="bold")
fig.text(0.02, 0.938, f"Kommune 1554 · centre {LAT},{LON} · fetched {NOWS[:19]}Z · EPSG:4326 display, NVDB EPSG:25833→4326 · "
         f"VERDICT: {verdict}  (MET 24h {min(temps):.1f}–{max(temps):.1f} °C) · readiness order, NOT dispatch",
         color=ACC, fontsize=11.5, weight="bold")

ax = fig.add_subplot(gs[:, 0]); ax.set_facecolor("#0a1620")
# sea/coast feel: all edges faint, scored coloured
for hw, col, lw, al in [("residential","#2a3a4a",0.5,0.7),("unclassified","#35506a",0.7,0.8),
                        ("tertiary","#4a7396",1.0,0.9),("secondary","#7fb2d9",1.4,0.95),("primary","#cfe6f7",1.8,1)]:
    segs = [[(p[1], p[0]) for p in e["geom"]] for e in edges if e["highway"] == hw]
    if segs: ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, alpha=al))
topsegs = [[(p[1], p[0]) for p in e["geom"]] for e in top]
ax.add_collection(LineCollection(topsegs, colors=ACC, linewidths=3.2, alpha=0.95))
for i, e in enumerate(top[:8], 1):
    ax.annotate(str(i), (e["centroid"][1], e["centroid"][0]), color="#000", fontsize=8, weight="bold",
                bbox=dict(boxstyle="circle,pad=0.25", fc=ACC, ec="none"), ha="center", va="center")
for p in pts: ax.plot(p["lon"], p["lat"], marker="s", ms=3, color=GR, alpha=0.8)
ax.set_xlim(7.38, 7.76); ax.set_ylim(63.0, 63.165)
ax.set_aspect(1/math.cos(math.radians(LAT))); ax.tick_params(colors=MUT, labelsize=8)
ax.set_title(f"GIS/OSM map — {len(edges):,} edges kept / {len(elements):,} ways raw · orange = top-15 ranked · ■ Trafikkdata ({len(pts)})",
             color=INK, fontsize=11, loc="left")
ax.annotate("N ↑", xy=(0.96, 0.96), xycoords="axes fraction", color=INK, fontsize=13, weight="bold")
for s in ax.spines.values(): s.set_color("#243447")

def panel(pos, title, body, fs=8.6):
    a = fig.add_subplot(pos); a.axis("off"); a.set_facecolor(PANEL)
    a.text(0.02, 0.98, title, transform=a.transAxes, color=CY, fontsize=11, weight="bold", va="top")
    a.text(0.02, 0.90, body, transform=a.transAxes, color=INK, fontsize=fs, va="top", family="monospace",
           linespacing=1.45)
    return a

routes = "\n".join(
  f"{i:>2}. {(e['ref'] or e['name'] or e['highway'])[:16]:16} sc{e['score']:5} AADT{e['aadt_max']:6} "
  f"acc{e['accidents']:3}(w{e['acc_winter']}) br{e['bridges_nvdb']} tun{e['tunnels_nvdb']} "
  f"{e['speed_nvdb'] or '—'}km/h {e['length_m']/1000:.2f}km"
  + (f" h{e['height_m']}m" if (e['height_m'] is not None and e['height_m']>=0) else " h~sea" if e['height_m'] is not None else "") + f" osm{e['osm_id']}"
  for i, e in enumerate(top, 1))
panel(gs[0, 1:], "ROUTES — top-15 OSM edges (per-edge join)", routes, 8.2)

m0 = met[0] if met else {}
panel(gs[1, 1], "TRUE CONDITIONS + PARAMS",
 f"MET now: {m0.get('temp')}°C {m0.get('symbol')} wind {m0.get('wind')} m/s\n"
 f" humidity {m0.get('humidity')}% precip {m0.get('precip')} mm/h\n"
 f"24h temp {min(temps):.1f}–{max(temps):.1f}°C → {verdict}\n"
 f"Trigger rule used: min24h ≤1°C = WATCH (air temp only)\n\n"
 f"SCORE = 35% AADT + 20% accidents + 15% class\n"
 f" +12% bridge/tunnel +10% speed +8% length\n"
 f"FEATURES/edge: highway,ref,name,surface,lanes,\n"
 f" maxspeed,bridge,tunnel,oneway,length,centroid,\n"
 f" AADT+heavy%,accidents+winter,bridges,tunnels,\n"
 f" speed,height(top40),trafikkdata_pts\n"
 f"JOIN: NVDB sampled ≤250m → nearest OSM vertex\n"
 f" ≤350m; accidents/bridges point→edge\n"
 f" matched: " + " ".join(f"{k} {v['matched_objects']}/{v['objects']}" for k, v in join_stats.items()))

panel(gs[1, 2], "APIS · TOOLS · REFERENCES · LICENCES",
 "NVDB 540 AADT / 570 accidents / 60 bridges /\n 581 tunnels / 105 speed — NLOD, Vegvesen\n"
 "OSM Overpass highway ways — ODbL © OSM\nMET locationforecast 2.0 compact — CC BY 4.0\n"
 "Kartverket høydedata DTM1 punkt — CC BY 4.0\nTrafikkdata GraphQL points — NLOD\n"
 "Kartverket kommuneinfo 1554 Averøy\n"
 "TOOLS: Python, requests, pyproj 25833→4326,\n matplotlib LineCollection, haversine,\n spatial grid 0.01°, canvas HTML twin\n"
 "REFS: vegsystemreferanse per NVDB object;\n OSM way id per edge (table); run = this fetch")

panel(gs[2, 1:], "METADATA · INSTRUCTIONS · LIMITS",
 f"fetched {NOWS[:19]}Z · bbox {BBOX}\n"
 f"counts: OSM {len(edges)} edges/{sum(len(e['geom']) for e in edges):,} geom nodes\n"
 f" NVDB 540:{len(aadt)} 570:{len(acc)} 60:{len(bridges)} 581:{len(tunnels)} 105:{len(speed)}\n"
 f" Trafikkdata pts in bbox: {len(pts)} (locations only)\n"
 "INSTRUCTIONS: rerun script (venv-geo) →\n plate+JSON+GeoJSON+HTML regenerated;\n"
 " hover edges in HTML; QGIS: load GeoJSON,\n style by score, EPSG:4326.\n"
 "LIMITS: NO DATEX road-surface temp/friction,\n residual salt, manual/R610 dose floor,\n"
 " ELRAPP ledger, Frost history — key/account/\n pilot-gated, labelled not fetched.\n"
 "→ Readiness research. NOT dispatch order.")

fig.savefig(f"{OUT}/averoy-scientific-gis-plate-2026-12-27.png", dpi=170, facecolor=BG)
print("plate saved; verdict", verdict, "top", [(e['ref'], e['score'], e['aadt_max']) for e in top[:5]])

# ---------- interactive HTML (offline canvas, embedded data) ----------
html_edges = [{"g": [[round(p[1],5), round(p[0],5)] for p in e["geom"]],
               "s": e["score"], "r": e["ref"] or e["name"] or e["highway"], "h": e["highway"],
               "a": e["aadt_max"], "acc": e["accidents"], "br": e["bridges_nvdb"],
               "sp": e["speed_nvdb"], "len": e["length_m"], "id": e["osm_id"], "ht": e["height_m"]}
              for e in edges]
meta_txt = html.escape(json.dumps({k: summary[k] for k in
    ("fetched_utc","verdict","temp_range_24h","counts","join_stats","score_formula")}, ensure_ascii=False, indent=1))
prov_txt = html.escape(json.dumps(prov, ensure_ascii=False, indent=1))
doc = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<title>Averøy Scientific GIS — salting readiness</title>
<style>body{{background:#070b10;color:#e8eef4;font-family:system-ui;margin:0;display:flex}}
#map{{flex:1.5}}#side{{flex:1;padding:16px;overflow:auto;height:100vh;box-sizing:border-box}}
h1{{font-size:19px}}h2{{color:#57b6ff;font-size:14px}}pre{{font-size:11px;white-space:pre-wrap;color:#c9d4e0}}
#tip{{position:fixed;background:#0d141c;border:1px solid #e8a33d;padding:8px;font-size:12px;display:none;pointer-events:none}}
.verdict{{color:#e8a33d;font-weight:bold}}</style></head><body>
<canvas id="map"></canvas><div id="side">
<h1>Averøy — Scientific GIS salting-readiness</h1>
<p class="verdict">VERDICT: {verdict} · MET 24h {min(temps):.1f}–{max(temps):.1f} °C · readiness, NOT dispatch</p>
<p>Hover an edge: OSM id, ref, class, score, AADT, accidents, bridges, speed, length, height.
Orange = top-15. Green squares = Trafikkdata points.</p>
<h2>Routes top-15</h2><pre>{html.escape(routes)}</pre>
<h2>Metadata / params / joins</h2><pre>{meta_txt}</pre>
<h2>APIs · provenance · licences</h2><pre>{prov_txt}</pre>
<h2>Instructions</h2><pre>Rerun averoy_scientific_gis_2026-12-27.py with venv-geo python.
QGIS: load averoy-scientific-gis-2026-12-27.geojson, style by score.
Limits: no DATEX surface temp/friction, residual, manual floor, ELRAPP, Frost.</pre>
</div><div id="tip"></div>
<script>
const E={json.dumps(html_edges)},TOP=new Set({json.dumps([e['osm_id'] for e in top])}),
PTS={json.dumps([[p['lon'],p['lat'],p['name']] for p in pts])};
const c=document.getElementById('map'),x=c.getContext('2d'),tip=document.getElementById('tip');
let W,H;function rs(){{W=c.width=innerWidth*0.6;H=c.height=innerHeight;draw()}}
const X0={BBOX[1]+0.03},X1={BBOX[3]-0.02},Y0={BBOX[0]+0.02},Y1={BBOX[2]-0.02};
const px=p=>[(p[0]-X0)/(X1-X0)*W,H-(p[1]-Y0)/(Y1-Y0)*H];
function draw(){{x.fillStyle='#0a1620';x.fillRect(0,0,W,H);
for(const e of E){{x.strokeStyle=TOP.has(e.id)?'#e8a33d':(e.h=='primary'?'#cfe6f7':e.h=='secondary'?'#7fb2d9':'#35506a');
x.lineWidth=TOP.has(e.id)?3:1;x.beginPath();e.g.forEach((p,i)=>{{const q=px(p);i?x.lineTo(q[0],q[1]):x.moveTo(q[0],q[1])}});x.stroke()}}
x.fillStyle='#3ddc97';for(const p of PTS){{const q=px(p);x.fillRect(q[0]-2,q[1]-2,4,4)}}}}
c.onmousemove=ev=>{{let best=null,bd=1e9;for(const e of E)for(const p of e.g){{const q=px(p),d=(q[0]-ev.clientX)**2+(q[1]-ev.clientY)**2;if(d<bd){{bd=d;best=e}}}}
if(best&&bd<900){{tip.style.display='block';tip.style.left=(ev.clientX+12)+'px';tip.style.top=(ev.clientY+12)+'px';
tip.innerHTML=`<b>${{best.r}}</b> ${{best.h}} score ${{best.s}}<br>AADT ${{best.a}} acc ${{best.acc}} bridges ${{best.br}} speed ${{best.sp||'—'}}<br>${{(best.len/1000).toFixed(2)}} km height ${{best.ht??'—'}} m<br>OSM ${{best.id}}`}}
else tip.style.display='none'}};
addEventListener('resize',rs);rs();
</script></body></html>"""
open(f"{OUT}/averoy-scientific-gis-2026-12-27.html", "w").write(doc)
print("html saved", len(doc))
