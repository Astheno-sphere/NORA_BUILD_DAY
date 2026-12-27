#!/usr/bin/env python3
"""Kristiansund: OR-Tools efficient-routing salting scenario + fixed plates.
Data: existing 2026-12-27 GeoJSON/JSON (real fetch). Solver/fleet/dose/cost = SCENARIO.
No trigger tonight (5.0C): saving is hypothetical trigger-night arithmetic, saving_verified=null.
"""
import json, math, os
from collections import deque
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import PatchCollection, LineCollection
from matplotlib.patches import Polygon as MplPoly, Rectangle

OUT = os.path.dirname(os.path.abspath(__file__))
gj = json.load(open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.geojson"))
meta = json.load(open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.json"))
coasts = json.load(open(f"{OUT}/kristiansund-coastline-cache.json"))
feats = gj["features"]
roads = [f for f in feats if f["properties"]["layer"] == "road_edge"]
buildings = [f for f in feats if f["properties"]["layer"] == "building"]
landuses = [f for f in feats if f["properties"]["layer"] == "landuse"]
waters = [f for f in feats if f["properties"]["layer"] == "water"]
top = meta["top_edges"]

# ---------------- solver scenario ----------------
# Service set: top-60 readiness edges (real scores/lengths). Depot = assumed scenario
# point at Kristiansund centre (NOT a real depot). Distances haversine x1.3 circuity
# (labelled proxy; no turn restrictions / arc-routing graph traversal yet).
sel = sorted(roads, key=lambda f: -f["properties"]["score"])[:60]
nodes = [(63.1103, 7.728)] + [tuple(f["properties"]["centroid"]) for f in sel]  # lat,lon
def hav(a, b):
    R = 6371.0; p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp = math.radians(b[0]-a[0]); dl = math.radians(b[1]-a[1])
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))
# Road-graph distances: nodes = OSM road vertices, edges = geometry segments.
# Deadhead travel follows real road geometry (no straight sea legs).
import heapq
from collections import defaultdict
adj=defaultdict(list)
def _key(pt): return (round(pt[0],5), round(pt[1],5))  # lon,lat
for f in roads:
    c=f["geometry"]["coordinates"]
    for a,b in zip(c,c[1:]):
        w=hav((a[1],a[0]),(b[1],b[0]))
        adj[_key(a)].append((_key(b),w)); adj[_key(b)].append((_key(a),w))
verts=list(adj)
def snap(latlon):
    return min(verts, key=lambda v:(v[0]-latlon[1])**2+(v[1]-latlon[0])**2)
snapped=[snap(n) for n in nodes]
def dijkstra(src):
    dist={src:0.0}; prev={}; pq=[(0.0,src)]
    while pq:
        d,u=heapq.heappop(pq)
        if d>dist.get(u,1e18): continue
        for v,w in adj[u]:
            nd=d+w
            if nd<dist.get(v,1e18): dist[v]=nd; prev[v]=u; heapq.heappush(pq,(nd,v))
    return dist,prev
_all=[dijkstra(s_) for s_ in snapped]
D=[[ _all[i][0].get(snapped[j], 999.0) for j in range(len(nodes))] for i in range(len(nodes))]
def graph_path(i,j):
    dist,prev=_all[i]; cur=snapped[j]; path=[cur]
    while cur!=snapped[i]:
        cur=prev.get(cur)
        if cur is None: return []
        path.append(cur)
    return path[::-1]
print("graph verts",len(verts),"maxD",max(max(r) for r in D))
service_km = sum(f["properties"]["length_m"] for f in sel)/1000
WIDTH_M = 7.0            # scenario carriageway width (assumption, no NVDB width joined)
SALT_NOK_T = 1200.0      # salting_baseline assumption
SPREAD_NOK_KM = 180.0    # salting_baseline assumption per lane-km treated
DRIVE_NOK_KM = 45.0      # scenario truck operating cost/km (assumption)
HOPPER_KG = 5000.0
# dose: baseline flat 20 g/m2; optimised dose by readiness/bridge, floor 10 cap 25 (scenario,
# NOT R610 manual floor - R610 missing). Bridge edges get +5 uplift.
def dose_opt(p):
    d = 10 + 10*(p["score"]/100)
    if p["bridges_nvdb"] or p["bridge_osm"]: d += 5
    return min(25.0, d)
salt_base = sum(20*WIDTH_M*f["properties"]["length_m"]/1000 for f in sel)      # kg
salt_opt = sum(dose_opt(f["properties"])*WIDTH_M*f["properties"]["length_m"]/1000 for f in sel)
demands = [0] + [int(round(dose_opt(f["properties"])*WIDTH_M*f["properties"]["length_m"]/1000)) for f in sel]

def route_cost(order):
    seq = [0]+order+[0]
    return sum(D[a][b] for a, b in zip(seq, seq[1:]))
# naive baseline: 1 truck, score order (the ranking plate alone implies this)
_un=set(range(1,61)); _cur=0; _nn=[]
while _un:
    _nxt=min(_un, key=lambda j:D[_cur][j]); _nn.append(_nxt); _un.remove(_nxt); _cur=_nxt
naive_km = route_cost(_nn)  # nearest-neighbour heuristic baseline (honest, not score-order strawman)
score_order_km = route_cost(list(range(1,61)))
# OR-Tools VRP: 3 trucks, hopper capacity, minimise deadhead travel
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
mgr = pywrapcp.RoutingIndexManager(len(nodes), 3, 0)
routing = pywrapcp.RoutingModel(mgr)
def dist_cb(i, j):
    return int(D[mgr.IndexToNode(i)][mgr.IndexToNode(j)]*1000)
transit = routing.RegisterTransitCallback(dist_cb)
routing.SetArcCostEvaluatorOfAllVehicles(transit)
def dem_cb(i):
    return demands[mgr.IndexToNode(i)]
dem = routing.RegisterUnaryTransitCallback(dem_cb)
routing.AddDimensionWithVehicleCapacity(dem, 0, [int(HOPPER_KG)]*3, True, "Salt")
params = pywrapcp.DefaultRoutingSearchParameters()
params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
params.time_limit.FromSeconds(20)
sol = routing.SolveWithParameters(params)
assert sol, "OR-Tools found no solution"
routes = []
for v in range(3):
    idx, order = routing.Start(v), []
    while not routing.IsEnd(idx):
        n = mgr.IndexToNode(idx)
        if n: order.append(n)
        idx = sol.Value(routing.NextVar(idx))
    routes.append(order)
opt_km = sum(route_cost(r) for r in routes)
# also 1-truck optimised for fair routing-only comparison
mgr1 = pywrapcp.RoutingIndexManager(len(nodes), 1, 0); r1 = pywrapcp.RoutingModel(mgr1)
t1 = r1.RegisterTransitCallback(lambda i, j: int(D[mgr1.IndexToNode(i)][mgr1.IndexToNode(j)]*1000))
r1.SetArcCostEvaluatorOfAllVehicles(t1)
s1 = r1.SolveWithParameters(params)
idx, o1 = r1.Start(0), []
while not r1.IsEnd(idx):
    n = mgr1.IndexToNode(idx)
    if n: o1.append(n)
    idx = s1.Value(r1.NextVar(idx))
one_km = route_cost(o1)

def total_nok(salt_kg, travel_km):
    return salt_kg/1000*SALT_NOK_T + service_km*SPREAD_NOK_KM + travel_km*DRIVE_NOK_KM
base_nok = total_nok(salt_base, naive_km)
opt_nok = total_nok(salt_opt, opt_km)
solver = {
  "scenario": "HYPOTHETICAL trigger night; tonight NO TRIGGER 5.0C. Readiness NOT dispatch.",
  "service_set": "top-60 readiness edges (real OSM/NVDB scores+lengths)",
  "service_km": round(service_km, 2), "depot": "assumed scenario point 63.1103,7.728 (not real depot)",
  "distance_proxy": "OSM road-graph Dijkstra deadhead between snapped centroids; no turn restrictions/oneway enforcement yet",
  "assumptions": {"width_m": WIDTH_M, "salt_nok_per_t": SALT_NOK_T, "spread_nok_per_km": SPREAD_NOK_KM,
                  "drive_nok_per_km": DRIVE_NOK_KM, "hopper_kg": HOPPER_KG,
                  "dose_baseline_g_m2": 20, "dose_opt": "10+10*score/100, +5 bridge, cap25 (NOT R610)"},
  "baseline_nearest_neighbour_km": round(naive_km,1), "score_order_km_for_reference_only": round(score_order_km,1),
  "ortools_1truck_km": round(one_km, 1),
  "ortools_3truck_km": round(opt_km, 1),
  "routes_edge_counts": [len(r) for r in routes],
  "salt_baseline_kg": round(salt_base), "salt_optimised_kg": round(salt_opt),
  "cost_baseline_nok": round(base_nok), "cost_optimised_nok": round(opt_nok),
  "scenario_saving_nok_per_event": round(base_nok-opt_nok),
  "scenario_saving_pct": round(100*(base_nok-opt_nok)/base_nok, 1),
  "saving_verified": None, "field_verified": 0,
  "why_not_run_before": "plates ranked readiness only; winter_lab was schematic-network scenario; "
                        "vegvesen_winter REFUSED at defaults; no real depot/fleet/dose/R610/DATEX, "
                        "so routing was never bound to Kristiansund edges until this scenario run",
}
json.dump(solver, open(f"{OUT}/kristiansund-solver-scenario-2026-12-27.json", "w"), indent=1)
print(json.dumps(solver, indent=1))

# ---------------- fixed telemetry plate ----------------
BG, PANEL, EDGE, TXT, MUT = "#0a0e12", "#10161d", "#263442", "#d9e6f0", "#8fa5b5"
CY, AM, GR, RD = "#38d6e8", "#ffb454", "#4ade80", "#f87171"
LAT = 63.1103
VIEW = (7.64, 7.84, 63.055, 63.145)  # widened south so marker 5 + scale visible
fig = plt.figure(figsize=(16, 10), dpi=200); fig.patch.set_facecolor(BG)
def panel(rect, title):
    ax = fig.add_axes(rect); ax.set_facecolor(PANEL); ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values(): s.set_color(EDGE); s.set_linewidth(1.2)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.add_patch(Rectangle((0, 92), 100, 8, fc="#16202a", ec="none"))
    ax.text(2, 96, title, color=CY, fontsize=10.5, weight="bold", va="center", family="DejaVu Sans Mono")
    return ax
def mono(ax, lines, y=88, dy=5.4, fs=8.2):
    for i, (txt, col) in enumerate(lines):
        ax.text(2, y-i*dy, txt, color=col, fontsize=fs, va="center", family="DejaVu Sans Mono")
axh = fig.add_axes([0.008, 0.945, 0.984, 0.048]); axh.axis("off"); axh.set_xlim(0, 100); axh.set_ylim(0, 10)
axh.add_patch(Rectangle((0, 0), 100, 10, fc="#16202a", ec=EDGE))
axh.text(1, 5, "KRISTIANSUND  TELEMETRY GIS  ·  OSM BUILDINGS+HEIGHTS · WATER/LANDUSE/ROADS/LABELS · SALTING READINESS",
         color=TXT, fontsize=12.5, weight="bold", va="center", family="DejaVu Sans Mono")
axh.text(99, 5, meta["verdict"], color=GR, fontsize=12, weight="bold", va="center", ha="right", family="DejaVu Sans Mono")

ax = fig.add_axes([0.008, 0.075, 0.575, 0.862]); ax.set_facecolor("#0a3049")
ax.set_xlim(VIEW[0], VIEW[1]); ax.set_ylim(VIEW[2], VIEW[3]); ax.set_aspect(1/math.cos(math.radians(LAT)))
ax.set_xticks([]); ax.set_yticks([])  # FIX: stray axis ticks removed
for s in ax.spines.values(): s.set_color(EDGE)
# land mask flood-fill (south+west sea seed, as before)
GW, GH = 900, 800; gridm = np.zeros((GH, GW), dtype=np.uint8)
for c in coasts:
    for (x1, y1), (x2, y2) in zip(c, c[1:]):
        n = max(2, int(max(abs(x2-x1)/(VIEW[1]-VIEW[0])*GW, abs(y2-y1)/(VIEW[3]-VIEW[2])*GH)*2))
        for t in np.linspace(0, 1, n):
            gx = int((x1+(x2-x1)*t-VIEW[0])/(VIEW[1]-VIEW[0])*GW); gy = int((y1+(y2-y1)*t-VIEW[2])/(VIEW[3]-VIEW[2])*GH)
            for ddy in (-1, 0, 1):
                for ddx in (-1, 0, 1):
                    if 0 <= gx+ddx < GW and 0 <= gy+ddy < GH: gridm[gy+ddy, gx+ddx] = 1
sea = np.zeros_like(gridm); dq = deque()
for gx in range(GW):
    if not gridm[0, gx]: sea[0, gx] = 1; dq.append((0, gx))
for gy in range(GH):
    if not gridm[gy, 0]: sea[gy, 0] = 1; dq.append((gy, 0))
while dq:
    gy, gx = dq.popleft()
    for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
        ny, nx = gy+dy, gx+dx
        if 0 <= ny < GH and 0 <= nx < GW and not gridm[ny, nx] and not sea[ny, nx]:
            sea[ny, nx] = 1; dq.append((ny, nx))
ax.imshow(np.ma.masked_where(sea == 1, np.ones_like(gridm, dtype=float)),
          extent=[VIEW[0], VIEW[1], VIEW[2], VIEW[3]], origin="lower",
          cmap=matplotlib.colors.ListedColormap(["#2a4436"]), alpha=0.95, zorder=0, aspect="auto")
LU = {"farmland":"#23301f","grass":"#1d2f24","forest":"#17301f","wood":"#17301f","residential":"#1b2430",
      "industrial":"#26222c","wetland":"#17333a","heath":"#2a2f1e","scrub":"#1e2f22","pitch":"#1d3a2a","park":"#1d3a2a"}
ax.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in landuses],
    fc=[LU.get(f["properties"].get("kind"), "#1a2733") for f in landuses], ec="none", alpha=0.9, zorder=1))
ax.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in waters],
    fc="#16405c", ec="#2b6a94", lw=0.4, zorder=2))
for c in coasts: ax.plot([p[0] for p in c], [p[1] for p in c], color="#3d7ea6", lw=0.7, zorder=3)
inview = [f for f in buildings if VIEW[0] <= f["geometry"]["coordinates"][0][0][0] <= VIEW[1]
          and VIEW[2] <= f["geometry"]["coordinates"][0][0][1] <= VIEW[3]]
ax.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in inview],
    fc="#33465c", ec="#5a748f", lw=0.25, alpha=0.95, zorder=4))
ext = [f for f in inview if f["properties"]["height_m"]]
for src, col in (("height_tag", AM), ("levels_x3m_est", CY)):
    polys = [MplPoly([(x+f["properties"]["height_m"]*0.000012, y+f["properties"]["height_m"]*0.000018)
                      for x, y in f["geometry"]["coordinates"][0]], closed=True)
             for f in ext if f["properties"]["height_source"] == src]
    if polys: ax.add_collection(PatchCollection(polys, fc=col, ec="#0a0e12", lw=0.2, alpha=0.75, zorder=5))
for cls, col, lw, z in [("service","#3a4a5a",0.35,6),("residential","#54687c",0.6,7),("unclassified","#54687c",0.6,7),
                        ("tertiary","#7d97ad",0.9,8),("secondary","#a8c4da",1.2,9)]:
    segs = [f["geometry"]["coordinates"] for f in roads if f["properties"]["highway"] == cls]
    if segs: ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, zorder=z))
for f in roads:
    if f["properties"]["highway"] in ("motorway", "trunk", "primary"):
        sc = f["properties"]["score"]; col = RD if sc >= 70 else AM if sc >= 40 else "#e8f2fa"
        c = f["geometry"]["coordinates"]
        ax.plot([p[0] for p in c], [p[1] for p in c], color=col, lw=2.0, zorder=10, solid_capstyle="round")
# solver routes (scenario) dashed cyan/amber/green over top-60 centroids
for r, col in zip(routes, [CY, AM, GR]):
    seq=[0]+r+[0]
    for a,b in zip(seq,seq[1:]):
        gp=graph_path(a,b)
        if gp: ax.plot([p[0] for p in gp],[p[1] for p in gp],color=col,lw=1.1,ls=(0,(4,3)),alpha=0.85,zorder=11)
ax.plot(nodes[0][1], nodes[0][0], "s", ms=8, color="white", mec="#0a0e12", zorder=12)
ax.text(nodes[0][1]+0.004, nodes[0][0]-0.004, "depot (assumed)", color=TXT, fontsize=7, zorder=14,
        bbox=dict(boxstyle="round,pad=0.18", fc="#0a0e12", ec="none", alpha=0.7))
for i, e in enumerate(top[:5], 1):
    lat, lon = e["centroid"]
    ax.plot(lon, lat, "o", ms=13, color=AM, mec="#0a0e12", zorder=13)
    ax.text(lon, lat, str(i), fontsize=7, weight="bold", ha="center", va="center", zorder=14)
# FIX: place labels only well inside view (no clipped Melkvikneset/Myran at panel edge)
for name, lon, lat, big in [("Kristiansund",7.728,63.105,1),("Nordlandet",7.752,63.108,1),("Innlandet",7.715,63.095,1),
                            ("Gomalandet",7.735,63.118,1),("Dale",7.775,63.122,1),("Byskogen",7.795,63.110,1),
                            ("Rensvik",7.800,63.085,1),("Klubbneset",7.685,63.104,0),
                            ("Breivika",7.770,63.106,0),("Fugløya",7.760,63.075,0),("Lasken",7.720,63.130,0)]:
    ax.text(lon, lat, name, color="#e8f2fa", fontsize=8 if big else 6.5, weight="bold" if big else "normal",
            ha="center", zorder=14, bbox=dict(boxstyle="round,pad=0.18", fc="#0a0e12", ec="none", alpha=0.65))
ax.annotate("", xy=(VIEW[1]-0.010, VIEW[3]-0.008), xytext=(VIEW[1]-0.010, VIEW[3]-0.023),
            arrowprops=dict(arrowstyle="-|>", color=TXT, lw=1.6))
ax.text(VIEW[1]-0.010, VIEW[3]-0.004, "N", color=TXT, ha="center", fontsize=10, weight="bold")
km_deg = 111.32*math.cos(math.radians(LAT)); bar = 2/km_deg
x0, y0 = VIEW[0]+0.010, VIEW[2]+0.006
ax.plot([x0, x0+bar], [y0]*2, color=TXT, lw=3, solid_capstyle="butt")
for xx, lab in [(x0, "0"), (x0+bar/2, "1"), (x0+bar, "2 km")]:
    ax.plot([xx, xx], [y0, y0+0.0025], color=TXT, lw=1.4)
    ax.text(xx, y0+0.004, lab, color=TXT, ha="center", fontsize=8)
# FIX: caption top-left, inset moved down so they no longer overlap
ax.text(VIEW[0]+0.006, VIEW[3]-0.005,
        f"buildings in view {len(inview)} · h-known {len(ext)} (amber=height tag, cyan=levels×3m est)\n"
        f"roads {len(roads)} edges · red/amber score ≥70/≥40 · dashed = OR-Tools graph route (solver chose 1 of 3 trucks)\n"
        f"EPSG:4326 · central Kristiansund bbox",
        color=MUT, fontsize=7.5, va="top", family="DejaVu Sans Mono",
        bbox=dict(boxstyle="round,pad=0.3", fc="#0a0e12", ec=EDGE, alpha=0.88), zorder=15)
axi = fig.add_axes([0.015, 0.500, 0.20, 0.24]); axi.set_facecolor("#14231f")
ZX = (7.715, 7.745, 63.103, 63.118); axi.set_xlim(ZX[0], ZX[1]); axi.set_ylim(ZX[2], ZX[3])
axi.set_aspect(1/math.cos(math.radians(LAT))); axi.set_xticks([]); axi.set_yticks([])
for sp in axi.spines.values(): sp.set_color(CY); sp.set_linewidth(1.4)
zb = [f for f in buildings if ZX[0] <= f["geometry"]["coordinates"][0][0][0] <= ZX[1]
      and ZX[2] <= f["geometry"]["coordinates"][0][0][1] <= ZX[3]]
axi.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in zb],
    fc="#3d5875", ec="#7d97ad", lw=0.4, zorder=3))
for src, col in (("height_tag", AM), ("levels_x3m_est", CY)):
    polys = [MplPoly([(x+f["properties"]["height_m"]*0.00006, y+f["properties"]["height_m"]*0.00009)
                      for x, y in f["geometry"]["coordinates"][0]], closed=True)
             for f in zb if f["properties"]["height_m"] and f["properties"]["height_source"] == src]
    if polys: axi.add_collection(PatchCollection(polys, fc=col, ec="#0a0e12", lw=0.3, alpha=0.85, zorder=4))
for f in roads:
    c = f["geometry"]["coordinates"]
    if ZX[0] <= c[0][0] <= ZX[1] and ZX[2] <= c[0][1] <= ZX[3]:
        axi.plot([p[0] for p in c], [p[1] for p in c], color="#9db8cc", lw=0.6, zorder=2)
axi.set_title(f"INSET Sentrum · buildings {len(zb)} · h-known {sum(1 for f in zb if f['properties']['height_m'])}",
              color=TXT, fontsize=7.5, weight="bold", family="DejaVu Sans Mono",
              bbox=dict(boxstyle="round,pad=0.25", fc="#0a0e12", ec=EDGE, alpha=0.9), pad=3)

cond = meta["conditions"]
ax1 = panel([0.592, 0.705, 0.40, 0.232], "01 · TRUE CONDITIONS + TRIGGERS  (MET live)")
lines = [(f"now {cond['temp_c']:.1f}°C  RH {cond['rh_pct']:.0f}%  wind {cond['wind_ms']:.1f} m/s", TXT),
         (f"24h min {cond['min24_c']:.1f}°C max {cond['max24_c']:.1f}°C precip {cond['precip24_mm']:.1f}mm dew {cond['dew_c']:.1f}°C", MUT)]
for t in meta["triggers"]:
    tag = "UNKNOWN" if t["hit"] is None else "TRIGGER" if t["hit"] else "  clear"
    col = AM if t["hit"] is None else RD if t["hit"] else GR
    lines.append((f"[{tag:7s}] {t['name']:<38s} {t['value']}", col))
mono(ax1, lines, y=86, dy=7.6, fs=8.0)

ax2 = panel([0.592, 0.475, 0.40, 0.222], "02 · TOP SALTING-READINESS EDGES  (per OSM edge)")
lines = [("# ref  name                  score  AADT acc win br km/h  len  h_m", CY)]
for i, e in enumerate(top, 1):
    nm = (e.get("name") or "(unnamed)")[:21]  # FIX: full names, no Wilhelm Dalls truncation
    lines.append((f"{i} {e.get('ref') or '-':<4s} {nm:<21s} {e['score']:5.1f} {e['aadt_max']:5d} {e['accidents']:3d} "
                  f"{e['acc_winter']:3d} {e['bridges_nvdb']:2d}  {e['speed_nvdb']:3d} {e['length_m']/1000:4.2f} {e['height_m'] or 0:4.1f}", TXT))
lines.append(("score 35%AADT 20%acc 15%class 12%bridge 10%speed 8%len · NOT dispatch", MUT))
mono(ax2, lines, y=86, dy=8.2, fs=7.9)

ax3 = panel([0.592, 0.165, 0.40, 0.302], "03 · PARAMS / SOLVER — FACTORED vs MISSING")
lines = []
for p in meta["params"]:
    st, name, val = p["status"], p["name"], p["detail"]
    if name.startswith("Graph routing"):
        st, val = "SCENARIO", f"OR-Tools VRP top-60: {naive_km:.0f}->{opt_km:.0f} km"
    col = GR if st == "FETCHED" else CY if st in ("DERIVED", "SCENARIO") else AM if st == "PARTIAL" else RD
    lines.append((f"[{st:8s}] {name:<33s} {val}", col))
lines.append((f"[SCENARIO] Dose/cost saving/event      {base_nok-opt_nok:,.0f} NOK ({100*(base_nok-opt_nok)/base_nok:.1f}%) unverified", CY))
mono(ax3, lines, y=87, dy=4.6, fs=7.5)

ax4 = panel([0.592, 0.075, 0.40, 0.082], "04 · REFERENCES / APIS / LICENCES")
mono(ax4, [("OSM Overpass ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0", MUT),
           ("OR-Tools VRP scenario · depot/dose/cost assumed · saving_verified=null", MUT),
           ("height: OSM height tag | building:levels×3.0m est | else footprint only", MUT)], y=78, dy=24, fs=7.8)
axf = fig.add_axes([0.008, 0.008, 0.984, 0.058]); axf.axis("off"); axf.set_xlim(0, 100); axf.set_ylim(0, 10)
axf.add_patch(Rectangle((0, 0), 100, 10, fc=PANEL, ec=EDGE))
st = meta["stats"]
axf.text(1, 6.8, f"fetched {meta['fetched_utc'][:19]}Z · central Kristiansund bbox {meta['bbox']} · kommune 1505 · "
         f"bldg {st['buildings']} (h {st['height_tag']}, lv {st['levels_est']}, unk {st['unknown_h']}, max {st['max_h_m']}m) · "
         f"water {st['water']} landuse {st['landuse']} coast {st['coastline_ways']} places {st['places']}",
         color=MUT, fontsize=7.4, family="DejaVu Sans Mono")
axf.text(1, 2.6, "FIXED v2: full names, no clipped labels/ticks, scale ticks, inset clear of caption · "
         "LIMITS: no DATEX/residual/R610/ELRAPP/real fleet — readiness + scenario, NOT dispatch",
         color=AM, fontsize=7.4, family="DejaVu Sans Mono")
fig.savefig(f"{OUT}/kristiansund-telemetry-gis-plate-fixed-2026-12-27.png", facecolor=BG)
plt.close(fig); print("telemetry fixed saved")

# ---------------- fixed Abhinav plate ----------------
CHAR, CREAM, TERRA = "#1C1A19", "#E8DFD0", "#D4835C"
fig = plt.figure(figsize=(12, 15), dpi=200); fig.patch.set_facecolor(CHAR)
# palette strip left 62%, header text right — FIX: no overlap
pal = [("#9DBB86","sage · clear"),("#D4A530","amber · watch"),("#C45545","red · first"),
       ("#D4835C","terracotta · selected"),("#5A7A7A","slate · water")]
for i, (hexv, lab) in enumerate(pal):
    x = 0.045 + i*0.122
    fig.patches.append(Rectangle((x, 0.965), 0.112, 0.014, transform=fig.transFigure, fc=hexv, ec="none"))
    fig.text(x, 0.958, hexv, color=CREAM, fontsize=7, family="DejaVu Sans Mono")
    fig.text(x, 0.948, lab, color="#9a9186", fontsize=7, family="DejaVu Sans Mono")
fig.text(0.955, 0.972, "KRISTIANSUND · 1505 · CENTRAL BBOX", color=CREAM, fontsize=8, ha="right", family="DejaVu Sans Mono")
fig.text(0.955, 0.958, "FETCHED 2026-12-27 03:44 UTC", color="#9a9186", fontsize=8, ha="right", family="DejaVu Sans Mono")
fig.text(0.045, 0.932, "where should the salt go first", color=CREAM, fontsize=15, style="italic", family="DejaVu Serif")
fig.text(0.955, 0.932, "3,245 edges · 14,150 buildings fetched", color="#9a9186", fontsize=8, ha="right", family="DejaVu Sans Mono")
ax = fig.add_axes([0.045, 0.380, 0.91, 0.540]); ax.set_facecolor("#223f45")
ax.set_xlim(VIEW[0], VIEW[1]); ax.set_ylim(VIEW[2], VIEW[3]); ax.set_aspect(1/math.cos(math.radians(LAT)))
ax.set_xticks([]); ax.set_yticks([])
for s in ax.spines.values(): s.set_color("#8a7f72")
ax.imshow(np.ma.masked_where(sea == 1, np.ones_like(gridm, dtype=float)),
          extent=[VIEW[0], VIEW[1], VIEW[2], VIEW[3]], origin="lower",
          cmap=matplotlib.colors.ListedColormap(["#2b2521"]), alpha=1, zorder=0, aspect="auto")
ax.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in inview],
    fc="#4a423a", ec="none", alpha=0.9, zorder=4))
ax.add_collection(PatchCollection([MplPoly(f["geometry"]["coordinates"][0], closed=True) for f in ext],
    fc="#D4A530", ec="none", alpha=0.85, zorder=5))
for cls, col, lw in [("residential","#6b6156",0.5),("tertiary","#8a7f72",0.8),("secondary","#cbbfa9",1.1)]:
    segs = [f["geometry"]["coordinates"] for f in roads if f["properties"]["highway"] == cls]
    if segs: ax.add_collection(LineCollection(segs, colors=col, linewidths=lw, zorder=6))
for f in roads:
    if f["properties"]["highway"] in ("motorway", "trunk", "primary"):
        sc = f["properties"]["score"]; col = "#C45545" if sc >= 70 else "#D4A530" if sc >= 40 else CREAM
        c = f["geometry"]["coordinates"]
        ax.plot([p[0] for p in c], [p[1] for p in c], color=col, lw=2.2, zorder=8, solid_capstyle="round")
for r, col in zip(routes, ["#5A7A7A", TERRA, "#9DBB86"]):
    seq=[0]+r+[0]
    for a,b in zip(seq,seq[1:]):
        gp=graph_path(a,b)
        if gp: ax.plot([p[0] for p in gp],[p[1] for p in gp],color=col,lw=1.2,ls=(0,(4,3)),alpha=0.9,zorder=9)
for i, e in enumerate(top[:5], 1):
    lat, lon = e["centroid"]
    ax.plot(lon, lat, "o", ms=15, color=TERRA, mec=CHAR, zorder=10)
    ax.text(lon, lat, str(i), fontsize=8, weight="bold", ha="center", va="center", zorder=11)
for name, lon, lat, big in [("KRISTIANSUND",7.728,63.102,1),("Nordlandet",7.752,63.108,0),("Gomalandet",7.735,63.120,0),
                            ("Dale",7.775,63.122,0),("Innlandet",7.715,63.093,0),("Frei",7.800,63.082,0)]:
    ax.text(lon, lat, name, color=CREAM, fontsize=11 if big else 8, weight="bold" if big else "normal",
            ha="center", zorder=11, bbox=dict(boxstyle="round,pad=0.2", fc=CHAR, ec="none", alpha=0.55))
ax.text(VIEW[0]+0.006, VIEW[3]-0.005, "EPSG:4326 · buildings cream, height-known amber · score ≥70 red / ≥40 amber · dashed solver scenario",
        color=CREAM, fontsize=7.5, va="top", family="DejaVu Sans Mono",
        bbox=dict(boxstyle="round,pad=0.3", fc=CHAR, ec="none", alpha=0.7), zorder=12)
ax.annotate("", xy=(VIEW[1]-0.010, VIEW[3]-0.010), xytext=(VIEW[1]-0.010, VIEW[3]-0.028),
            arrowprops=dict(arrowstyle="-|>", color=CREAM, lw=2))
ax.text(VIEW[1]-0.010, VIEW[3]-0.005, "N", color=CREAM, ha="center", fontsize=11, weight="bold")
x0, y0 = VIEW[0]+0.010, VIEW[2]+0.007
ax.plot([x0, x0+bar], [y0]*2, color=CREAM, lw=3, solid_capstyle="butt")
for xx, lab in [(x0, "0"), (x0+bar/2, "1"), (x0+bar, "2 km")]:
    ax.plot([xx, xx], [y0, y0+0.003], color=CREAM, lw=1.4)
    ax.text(xx, y0+0.005, lab, color=CREAM, ha="center", fontsize=8)
# three columns; FIX: full status words FETCHED/DERIVED/PARTIAL/MISSING/SCENARIO
cols = [(0.045, "01 · TRUE CONDITIONS"), (0.375, "02 · FIRST EDGES, PER OSM EDGE"), (0.705, "03 · PARAMS — FACTORED / MISSING")]
for x, t in cols:
    fig.text(x, 0.358, t, color=TERRA, fontsize=9, weight="bold", family="DejaVu Sans Mono")
    fig.add_artist(plt.Line2D([x, x+0.25], [0.351, 0.351], color="#8a7f72", lw=0.8, transform=fig.transFigure))
y = 0.334
fig.text(0.045, y, "5.0°C  RH 87%  wind 8.4 m/s", color=CREAM, fontsize=11, weight="bold", family="DejaVu Sans Mono"); y -= 0.018
for txt in ["24h 3.8–5.5°C · precip 1.2 mm", "dew 3.0°C · spread 2.0 K (derived)", "",
            "clear    Air temp <= +1C  min24h 3.8C", "clear    Air temp <= 0C  now 5.0C",
            "clear    Dew spread <= 1K  2.0K", "TRIGGER  Precipitation 24h > 0  1.2 mm",
            "clear    Humidity >= 90%  87.0%", "clear    Wind >= 10 m/s  8.4 m/s",
            "TRIGGER  Bridge decks  5 bridges", "UNKNOWN  Road-surface temp  NOT FETCHED"]:
    c = "#C45545" if txt.startswith("TRIGGER") else "#D4A530" if txt.startswith("UNKNOWN") else "#9DBB86" if txt.startswith("clear") else "#cbbfa9"
    fig.text(0.045, y, txt, color=c, fontsize=7.8, family="DejaVu Sans Mono"); y -= 0.0135
y = 0.334
fig.text(0.375, y, "#  ref/name                score   AADT  acc", color="#9a9186", fontsize=7.8, family="DejaVu Sans Mono"); y -= 0.016
for i, e in enumerate(top, 1):
    fig.text(0.375, y, f"{i}  {e.get('ref') or '-'} {(e.get('name') or '(unnamed)'):<20s} {e['score']:5.1f} {e['aadt_max']:6,d} {e['accidents']:4d}",
             color=CREAM, fontsize=7.8, family="DejaVu Sans Mono"); y -= 0.0135
y -= 0.004
for txt in ["score = .35 AADT + .20 acc + .15 class", "+ .12 bridge + .10 speed + .08 length",
            f"solver scenario: {naive_km:.0f}->{opt_km:.0f} km, saving", f"{base_nok-opt_nok:,.0f} NOK/event unverified",
            "readiness order — NOT dispatch"]:
    fig.text(0.375, y, txt, color="#9a9186", fontsize=7.8, family="DejaVu Sans Mono"); y -= 0.0135
y = 0.334
for p in meta["params"]:
    st = "SCENARIO" if p["name"].startswith("Graph routing") else p["status"]
    c = {"FETCHED":"#9DBB86","DERIVED":"#5A7A7A","PARTIAL":"#D4A530","MISSING":"#C45545","SCENARIO":TERRA}[st]
    _short={"OSM buildings + height/levels":"OSM buildings+heights","OSM water/landuse/coast/labels":"OSM water/landuse/labels",
    "NVDB 570 accidents + winter":"NVDB 570 accidents","NVDB 60 bridges / 581 tunnels":"NVDB 60/581 br/tun",
    "MET air T/RH/wind/precip 24h":"MET T/RH/wind/precip","Dew point / frost spread (derived)":"Dew/frost spread",
    "DATEX road-surface T / friction":"DATEX surface-T/friction","Frost history / ERA5 backtest":"Frost/ERA5 history",
    "Manual R610 dose floor/clauses":"R610 dose floors","Residual salt / brine / plough":"Residual/brine/plough",
    "ELRAPP event ledger / costs":"ELRAPP ledger/costs","Graph routing / forbidden turns":"Graph routing solver"}
    fig.text(0.705, y, f"{st:<8s} {_short.get(p['name'],p['name'])}", color=c, fontsize=7.6, family="DejaVu Sans Mono"); y -= 0.0135
fig.text(0.045, 0.098, "SALTING", color=CREAM, fontsize=44, weight="bold")
fig.text(0.375, 0.098, "READINESS", color=TERRA, fontsize=44, weight="bold")
fig.text(0.045, 0.075, "No trigger tonight — 5.0°C over Kristiansund. When it drops, these edges go first.",
         color=CREAM, fontsize=12, style="italic", family="DejaVu Serif")
fig.text(0.045, 0.058, "Every number computed per OSM edge: NVDB AADT, accidents, bridges, speed joined to 3,245 edges;\n"
         "14,150 buildings fetched, height only where OSM knows it. DATEX road-surface temperature still unknown.\n"
         "Dashed routes = OR-Tools scenario (assumed depot/dose/cost), saving unverified, not dispatch.",
         color="#cbbfa9", fontsize=9, va="top")
fig.text(0.045, 0.018, "Source: OSM Overpass (ODbL) · NVDB / Trafikkdata (NLOD) · MET / Kartverket (CC BY 4.0) · fetched 2026-12-27 03:44 UTC",
         color="#9a9186", fontsize=7.5, family="DejaVu Sans Mono")
fig.text(0.955, 0.018, "NORA · decision compiler", color="#9a9186", fontsize=7.5, ha="right", family="DejaVu Sans Mono")
fig.savefig(f"{OUT}/kristiansund-telemetry-abhinav-v2-plate-fixed-2026-12-27.png", facecolor=CHAR)
plt.close(fig); print("abhinav fixed saved")
