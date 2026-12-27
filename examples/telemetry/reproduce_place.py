#!/usr/bin/env python3
"""Reproduce telemetry + solved + Abhinav salting visuals for ANY Norwegian place.

One command, live keyless data only (OSM Overpass, NVDB, MET, Kartverket):
  python reproduce_place.py --place Alesund --kommune 1507 \
      --centre 62.4722,6.1495 --bbox 62.44,6.10,62.50,6.26 --out out/alesund

Outputs in --out: <slug>-telemetry.png, <slug>-abhinav.png,
<slug>-data.json (provenance+top edges+solver), <slug>.geojson (QGIS).
Identity v3 (Alesund fineness lock): docs/TELEMETRY-GIS-IDENTITY-LOCK.md
section V3 + docs/NORA-PLAYBOOK-PROMPT.md sections 13-16. Inner roads/lanes
(residential/service/living_street/pedestrian/footway/path/cycleway/track)
are fetched, scored (inner_score), rendered and tabled separately from main
roads; pedestrian lanes are streeing (gritting) candidates, never vehicle VRP. Readiness/scenario only, NOT dispatch. Missing data is
labelled MISSING, never invented; building height only from OSM
height / building:levels x3m (labelled estimate), else unknown.
Solver: OR-Tools VRP if installed, else nearest-neighbour, both labelled;
depot/dose/cost are stated scenario assumptions, saving_verified=null.
"""
import argparse, json, math, os, re, sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import requests
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PatchCollection
from matplotlib.patches import Polygon as MplPoly, Rectangle
import numpy as np
from pyproj import Transformer

H = {"X-Client": "nbd-nora-build-day",
     "User-Agent": "NORA_BUILD_DAY research (github.com/Astheno-sphere/NORA_BUILD_DAY)"}
NOW = datetime.now(timezone.utc); NOWS = NOW.isoformat()
tr33 = Transformer.from_crs(25833, 4326, always_xy=True)
tr33f = Transformer.from_crs(4326, 25833, always_xy=True)

def hav(a, b):
    R = 6371000; p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = math.radians(b[0]-a[0]), math.radians(b[1]-a[1])
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(h))

def overpass(q):
    r = requests.post("https://overpass-api.de/api/interpreter",
                      data={"data": q}, headers=H, timeout=300)
    r.raise_for_status(); return r.json()

def parse_h(v):
    if v is None: return None
    m = re.search(r"[\d.]+", str(v)); return float(m.group()) if m else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--place", required=True)
    ap.add_argument("--kommune", required=True, help="4-digit kommunenummer, e.g. 1507")
    ap.add_argument("--centre", required=True, help="lat,lon")
    ap.add_argument("--bbox", required=True, help="S,W,N,E fetch bbox (keep central, ~0.06x0.16 deg)")
    ap.add_argument("--out", default="out")
    ap.add_argument("--county", type=int, default=None, help="fylke nr for Trafikkdata (optional)")
    a = ap.parse_args()
    LAT, LON = map(float, a.centre.split(","))
    BBOX = tuple(map(float, a.bbox.split(",")))          # S,W,N,E
    # v3 fineness: view crops fetch bbox (less empty sea), fetch stays full bbox
    _dx,_dy=(BBOX[3]-BBOX[1])*.06,(BBOX[2]-BBOX[0])*.18
    VIEW = (BBOX[1]+_dx, BBOX[3]-_dx, BBOX[0]+_dy, BBOX[2]-_dy)
    slug = re.sub(r"[^a-z0-9]+", "-", a.place.lower()).strip("-")
    os.makedirs(a.out, exist_ok=True)
    prov = {}

    # ---- OSM layers + roads (live) ----
    b = ",".join(map(str, BBOX))
    layers = overpass(f"""[out:json][timeout:240];(
     way["building"]({b}); way["building:part"]({b});
     way["natural"~"water|wood|scrub|heath|wetland|beach|rock"]({b});
     way["landuse"]({b}); way["leisure"~"park|pitch|common"]({b});
     way["natural"="coastline"]({b});
     node["place"~"town|village|hamlet|suburb|locality|neighbourhood"]({b}););out geom;""")
    roads_osm = overpass(f'[out:json][timeout:240];way["highway"]({b});out geom;')
    prov["OSM Overpass"] = {"endpoint": "overpass-api.de", "bbox": BBOX, "fetched": NOWS,
                            "licence": "ODbL (c) OpenStreetMap contributors"}
    buildings, waters, landuses, coasts, places = [], [], [], [], []
    for e in layers["elements"]:
        t = e.get("tags", {})
        if e["type"] == "node" and "place" in t:
            if t.get("name"): places.append({"name": t["name"], "lat": e["lat"], "lon": e["lon"]})
            continue
        geom = [(g["lon"], g["lat"]) for g in e.get("geometry", [])]
        if len(geom) < 2: continue
        if "building" in t or "building:part" in t:
            h, src = parse_h(t.get("height")), "height_tag"
            lv = parse_h(t.get("building:levels"))
            if h is None and lv: h, src = lv*3.0, "levels_x3m_est"
            if h is None: src = "unknown_footprint_only"
            buildings.append({"id": e["id"], "geom": geom, "height_m": h, "height_source": src})
        elif t.get("natural") == "coastline": coasts.append(geom)
        elif t.get("natural") == "water": waters.append(geom)
        elif "landuse" in t or "natural" in t or "leisure" in t:
            landuses.append({"geom": geom, "kind": t.get("landuse") or t.get("natural") or t.get("leisure")})

    KEEP = {"motorway","trunk","primary","secondary","tertiary","unclassified","residential",
            "living_street","service","road","motorway_link","primary_link","secondary_link","tertiary_link",
            "pedestrian","footway","path","cycleway","track","steps","corridor"}
    MAIN = {"motorway","trunk","primary","secondary","tertiary","motorway_link","primary_link","secondary_link","tertiary_link"}
    INNER_VEHICLE = {"unclassified","residential","living_street","service","road","track"}
    INNER_PED = {"pedestrian","footway","path","cycleway","steps","corridor"}
    edges = []
    for e in roads_osm["elements"]:
        t = e.get("tags", {}); hw = t.get("highway")
        if hw not in KEEP: continue
        geom = [(g["lat"], g["lon"]) for g in e.get("geometry", [])]
        if len(geom) < 2: continue
        edges.append({"osm_id": e["id"], "highway": hw, "ref": t.get("ref"), "name": t.get("name"),
                      "bridge_osm": t.get("bridge"), "surface": t.get("surface"), "lanes": t.get("lanes"),
                      "maxspeed_osm": t.get("maxspeed"), "geom": geom,
                      "length_m": round(sum(hav(geom[i], geom[i+1]) for i in range(len(geom)-1)), 1),
                      "centroid": [sum(p[0] for p in geom)/len(geom), sum(p[1] for p in geom)/len(geom)],
                      "aadt_max": 0, "accidents": 0, "acc_winter": 0, "bridges_nvdb": 0,
                      "tunnels_nvdb": 0, "speed_nvdb": 0, "nvdb_refs": Counter(), "height_m": None})
    print(f"{a.place}: {len(edges)} edges, {len(buildings)} buildings", flush=True)
    if not edges: sys.exit("no road edges in bbox - widen bbox")

    grid = defaultdict(list); CELL = 0.004
    for i, e in enumerate(edges):
        for p in e["geom"]: grid[(int(p[0]/CELL), int(p[1]/CELL))].append((i, p[0], p[1]))
    KX = 111320*math.cos(math.radians(LAT)); KY = 110540
    def nearest(lat, lon, max_m=350):
        best, bd2 = None, 1e18; ci, cj = int(lat/CELL), int(lon/CELL)
        for di in (-1,0,1):
            for dj in (-1,0,1):
                for i, plat, plon in grid.get((ci+di, cj+dj), []):
                    d2 = ((plon-lon)*KX)**2 + ((plat-lat)*KY)**2
                    if d2 < bd2: bd2, best = d2, i
        bd = math.sqrt(bd2)
        return (best, bd) if bd <= max_m else (None, bd)
    def sample(pts, step=250):
        if len(pts) <= 1: return pts
        out, acc = [pts[0]], 0
        for i in range(1, len(pts)):
            acc += hav(pts[i-1][:2], pts[i][:2])
            if acc >= step: out.append(pts[i]); acc = 0
        out.append(pts[-1]); return out

    # ---- NVDB per-edge join (live, kommune + kartutsnitt UTM33) ----
    x0, y0 = tr33f.transform(BBOX[1], BBOX[0]); x1, y1 = tr33f.transform(BBOX[3], BBOX[2])
    kart = f"{int(x0)},{int(y0)},{int(x1)},{int(y1)}"
    def nvdb(tid):
        url = f"https://nvdbapiles.atlas.vegvesen.no/vegobjekter/api/v4/vegobjekter/{tid}"
        # kartutsnitt only: NVDB kommune codes can lag kommunereform (Alesund 1507 returns 0 rows)
        params = {"kartutsnitt": kart,
                  "inkluder": "egenskaper,lokasjon,geometri", "antall": 1000}
        objs, pages, seen, status = [], 0, set(), None
        while url and pages < 80:
            r = requests.get(url, headers=H, timeout=60, params=params if pages == 0 else None)
            status = r.status_code; pages += 1
            if not r.ok: break
            page = r.json().get("objekter", [])
            new = [o for o in page if o.get("id") not in seen]
            seen.update(o.get("id") for o in page); objs += new
            if not new: break
            url = ((r.json().get("metadata") or {}).get("neste") or {}).get("href")
        prov[f"NVDB {tid}"] = {"status": status, "rows": len(objs), "fetched": NOWS,
                               "licence": "NLOD (Statens vegvesen)"}
        print("nvdb", tid, len(objs), status, flush=True); return objs
    def props(o): return {e.get("navn"): e.get("verdi") for e in o.get("egenskaper", [])}
    def wkt_pts(o):
        w = ((o.get("geometri") or {}).get("wkt") or ""); pts = []
        for m in re.finditer(r"(-?\d+\.?\d*)\s+(-?\d+\.?\d*)", w.split("(", 1)[-1]):
            x, y = float(m.group(1)), float(m.group(2))
            if x > 10000:
                lon, lat = tr33.transform(x, y); pts.append((lat, lon))
        return pts
    join = {}
    for label, tid, fn in [
        ("aadt", 540, lambda e, o: e.__setitem__("aadt_max", max(e["aadt_max"], props(o).get("ÅDT, total") or 0))),
        ("accidents", 570, lambda e, o: (e.__setitem__("accidents", e["accidents"]+1),
            e.__setitem__("acc_winter", e["acc_winter"] + (props(o).get("Måned (Ny)") in (11,12,1,2,3))))),
        ("bridges", 60, lambda e, o: e.__setitem__("bridges_nvdb", e["bridges_nvdb"]+1)),
        ("tunnels", 581, lambda e, o: e.__setitem__("tunnels_nvdb", e["tunnels_nvdb"]+1)),
        ("speed", 105, lambda e, o: e.__setitem__("speed_nvdb", max(e["speed_nvdb"], props(o).get("Fartsgrense") or 0))),
    ]:
        objs = nvdb(tid); matched = 0
        for o in objs:
            pts = [p for p in wkt_pts(o) if BBOX[0]-0.01 <= p[0] <= BBOX[2]+0.01 and BBOX[1]-0.01 <= p[1] <= BBOX[3]+0.01]
            sp = sample(pts) if label in ("aadt", "speed") else ([pts[len(pts)//2]] if pts else [])
            hit = False
            for p in sp:
                i, d = nearest(p[0], p[1])
                if i is not None: fn(edges[i], o); hit = True
            matched += hit
        join[label] = {"objects": len(objs), "matched": matched}
        print("join", label, join[label], flush=True)

    classw = {"motorway":1,"trunk":1,"primary":1,"secondary":.85,"tertiary":.7,"unclassified":.55,"residential":.5,
              "living_street":.45,"service":.35,"road":.4,"track":.25,"pedestrian":.5,"footway":.45,"path":.35,
              "cycleway":.4,"steps":.3,"corridor":.3,"motorway_link":.9,"primary_link":.9,"secondary_link":.8,"tertiary_link":.65}
    maxa = max([e["aadt_max"] for e in edges]+[1]); maxacc = max([e["accidents"] for e in edges]+[1])
    for e in edges:
        e["score"] = round(100*(0.35*e["aadt_max"]/maxa + 0.20*e["accidents"]/maxacc
            + 0.15*classw.get(e["highway"], .4)
            + 0.12*min(e["bridges_nvdb"]+e["tunnels_nvdb"]+(1 if e["bridge_osm"] else 0), 3)/3
            + 0.10*(e["speed_nvdb"] or 0)/90 + 0.08*min(e["length_m"], 2000)/2000), 1)
    # inner_score: inner roads/lanes judged on their own terms, not crushed by
    # main-road AADT. Vehicle inner: accidents/class/length/speed/bridge.
    # Pedestrian lanes: class/length/bridge + named-place exposure proxy (name present).
    maxacc_i = max([e["accidents"] for e in edges if e["highway"] not in MAIN]+[1])
    for e in edges:
        ped = e["highway"] in INNER_PED
        e["inner_score"] = round(100*(0.30*e["accidents"]/maxacc_i + 0.25*classw.get(e["highway"],.3)
            + 0.20*min(e["length_m"],800)/800 + 0.15*min(e["bridges_nvdb"]+(1 if e["bridge_osm"] else 0),2)/2
            + (0.10*(1 if e["name"] else .3) if ped else 0.10*min(e["speed_nvdb"] or 30,50)/50)),1) if e["highway"] not in MAIN else None
        e["lane_kind"] = "main" if e["highway"] in MAIN else "inner_vehicle" if e["highway"] in INNER_VEHICLE else "inner_pedestrian"
    by_class = {}
    for e in edges:
        c = by_class.setdefault(e["highway"], {"edges":0,"km":0.0}); c["edges"]+=1; c["km"]=round(c["km"]+e["length_m"]/1000,2)
    ranked = sorted([e for e in edges if e["aadt_max"] or e["accidents"]
                     or e["highway"] in ("motorway","trunk","primary","secondary")], key=lambda x: -x["score"])
    top = ranked[:8]
    top_inner = sorted([e for e in edges if e["lane_kind"]=="inner_vehicle"], key=lambda x:-x["inner_score"])[:5]
    top_ped = sorted([e for e in edges if e["lane_kind"]=="inner_pedestrian"], key=lambda x:-x["inner_score"])[:5]
    for e in ranked[:40]:  # Kartverket DTM1 top-40 centroids
        try:
            r = requests.get("https://ws.geonorge.no/hoydedata/v1/punkt", headers=H, timeout=30,
                             params={"nord": e["centroid"][0], "ost": e["centroid"][1], "koordsys": 4258})
            pk = (r.json().get("punkter") or []) if r.ok else []
            if pk: e["height_m"] = pk[0].get("z")
        except Exception: pass

    # ---- MET + triggers ----
    met = requests.get("https://api.met.no/weatherapi/locationforecast/2.0/compact",
                       params={"lat": LAT, "lon": LON}, headers=H, timeout=30).json()
    ts = met["properties"]["timeseries"][:24]
    cur = ts[0]["data"]["instant"]["details"]
    temps = [x["data"]["instant"]["details"]["air_temperature"] for x in ts]
    precip = sum(x["data"].get("next_1_hours", {}).get("details", {}).get("precipitation_amount", 0) for x in ts)
    T, RH, WIND = cur["air_temperature"], cur["relative_humidity"], cur["wind_speed"]
    al = 17.27*T/(237.7+T) + math.log(RH/100); dew = 237.7*al/(17.27-al)
    verdict = "NO SALTING TRIGGER" if min(temps) > 1 else "CHECK ROAD-SURFACE TEMP (DATEX)"
    triggers = [("Air min24h <= +1C pre-salt", f"{min(temps):.1f}C", min(temps) <= 1),
                ("Air now <= 0C ice", f"{T:.1f}C", T <= 0),
                ("Dew spread <= 1K frost", f"{T-dew:.1f}K", T-dew <= 1),
                ("Precip 24h wash-off", f"{precip:.1f}mm", precip > 0),
                ("Humidity >= 90%", f"{RH:.0f}%", RH >= 90),
                ("Wind >= 10 m/s blow-off", f"{WIND:.1f}m/s", WIND >= 10),
                ("Bridge decks top routes", f"{sum(e['bridges_nvdb'] for e in top)}", True),
                ("Road-surface T DATEX", "NOT FETCHED", None)]
    prov["MET"] = {"fetched": NOWS, "licence": "CC BY 4.0 (MET Norway)"}
    prov["DATEX/Frost/R610/residual/ELRAPP"] = {"status": "MISSING key/account/pilot-gated"}

    # ---- Solver scenario: top-60 edges, road-graph Dijkstra deadhead ----
    adj = defaultdict(list)
    for e in edges:
        g = e["geom"]
        for i in range(len(g)-1):
            d = hav(g[i], g[i+1]); adj[g[i]].append((g[i+1], d)); adj[g[i+1]].append((g[i], d))
    verts = list(adj)
    def snap(p): return min(verts, key=lambda v: (v[0]-p[0])**2 + (v[1]-p[1])**2)
    comp = {}; cid = 0
    for v in verts:
        if v in comp: continue
        dq = deque([v]); comp[v] = cid
        while dq:
            u = dq.popleft()
            for w, _ in adj[u]:
                if w not in comp: comp[w] = cid; dq.append(w)
        cid += 1
    main_comp = Counter(comp.values()).most_common(1)[0][0]
    sel_main = [e for e in ranked if comp[snap(tuple(e["centroid"]))] == main_comp][:45]
    sel_inner = [e for e in sorted([x for x in edges if x["lane_kind"]=="inner_vehicle"], key=lambda x:-x["inner_score"])
                 if comp[snap(tuple(e["centroid"]))] == main_comp and e not in sel_main][:15]
    sel = sel_main + sel_inner  # 45 main + 15 inner-vehicle; pedestrian lanes excluded from vehicle VRP
    nodes = [(LAT, LON)] + [tuple(e["centroid"]) for e in sel]
    snapped = [snap(p) for p in nodes]
    import heapq
    def dijkstra(src):
        dist = {src: 0}; pq = [(0, src)]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist.get(u, 1e18): continue
            for v, w in adj[u]:
                nd = d + w
                if nd < dist.get(v, 1e18): dist[v] = nd; heapq.heappush(pq, (nd, v))
        return dist
    D = []
    for s in snapped:
        dist = dijkstra(s)
        D.append([dist.get(t, hav(nodes[i], nodes[j])*1.3) for j, t in enumerate(snapped)])  # hav=metres; fallback=circuity proxy, disconnected component
    def nn_route():
        un, cur_i, route, tot = set(range(1, len(nodes))), 0, [0], 0
        while un:
            nxt = min(un, key=lambda j: D[cur_i][j]); tot += D[cur_i][nxt]; route.append(nxt); un.remove(nxt); cur_i = nxt
        return route + [0], tot + D[cur_i][0]
    nn_r, nn_m = nn_route(); method = "nearest-neighbour (ortools absent)"
    opt_r, opt_m = nn_r, nn_m
    try:
        from ortools.constraint_solver import pywrapcp, routing_enums_pb2
        mgr = pywrapcp.RoutingIndexManager(len(nodes), 1, 0)
        routing = pywrapcp.RoutingModel(mgr)
        cb = routing.RegisterTransitCallback(lambda i, j: int(D[mgr.IndexToNode(i)][mgr.IndexToNode(j)]))
        routing.SetArcCostEvaluatorOfAllVehicles(cb)
        par = pywrapcp.DefaultRoutingSearchParameters()
        par.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
        par.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
        par.time_limit.FromSeconds(20)
        sol = routing.SolveWithParameters(par)
        if sol:
            idx, opt_r = routing.Start(0), []
            while not routing.IsEnd(idx):
                opt_r.append(mgr.IndexToNode(idx)); idx = sol.Value(routing.NextVar(idx))
            opt_r.append(0); opt_m = sol.ObjectiveValue(); method = "OR-Tools VRP 1 truck, 20s GLS"
    except Exception as ex:
        print("ortools unavailable:", ex)
    service_km = sum(e["length_m"] for e in sel)/1000
    dose, salt_kr, spread_kr = 15, 1.2, 180  # g/m2, NOK/kg, NOK/km scenario assumptions
    def cost(route_m):
        salt_kg = service_km*1000*7*dose/1000
        return salt_kg, salt_kg*salt_kr + route_m/1000*spread_kr
    nn_salt, nn_cost = cost(nn_m); opt_salt, opt_cost = cost(opt_m)
    solver = {"method": method, "service_edges": len(sel), "service_km": round(service_km, 2),
              "depot": f"assumed scenario centre {LAT},{LON} (not a real depot)",
              "nn_km": round(nn_m/1000, 1), "opt_km": round(opt_m/1000, 1),
              "nn_cost_nok_event": round(nn_cost), "opt_cost_nok_event": round(opt_cost),
              "scenario_saving_nok_event": round(nn_cost-opt_cost),
              "assumptions": f"dose {dose} g/m2, width 7m, salt {salt_kr} NOK/kg, spread {spread_kr} NOK/km, deadhead on OSM road graph",
              "saving_verified": None, "note": "hypothetical trigger-night scenario, NOT dispatch"}
    print("solver", solver, flush=True)

    stats = {"buildings": len(buildings),
             "height_tag": sum(b["height_source"] == "height_tag" for b in buildings),
             "levels_est": sum(b["height_source"] == "levels_x3m_est" for b in buildings),
             "unknown_h": sum(b["height_source"] == "unknown_footprint_only" for b in buildings),
             "edges": len(edges), "water": len(waters), "landuse": len(landuses)}
    params = [("OSM graph per-edge", "FETCHED", f"{len(edges)} edges"),
              ("OSM buildings+heights", "FETCHED", f"{stats['buildings']} bldg {stats['height_tag']}h {stats['levels_est']}lv"),
              ("NVDB 540 AADT", "FETCHED", f"{join['aadt']['matched']}/{join['aadt']['objects']}"),
              ("NVDB 570 accidents", "FETCHED", f"{join['accidents']['matched']}/{join['accidents']['objects']}"),
              ("NVDB 60/581 br/tun", "FETCHED", f"{join['bridges']['matched']}/{join['bridges']['objects']} br"),
              ("NVDB 105 speed", "FETCHED", f"{join['speed']['matched']}/{join['speed']['objects']}"),
              ("MET T/RH/wind/precip", "FETCHED", f"{T:.1f}C RH{RH:.0f}%"),
              ("Dew point derived", "DERIVED", f"{dew:.1f}C spread {T-dew:.1f}K"),
              ("Kartverket DTM1", "PARTIAL", "top-40 centroids"),
              ("Inner roads/lanes", "FETCHED", f"{sum(v['edges'] for k,v in by_class.items() if k not in MAIN)} edges res/serv/foot/path"),
              ("Solver routing", "SCENARIO", method+" 45main+15inner"),
              ("DATEX surface T/friction", "MISSING", "account needed"),
              ("Frost/ERA5, R610, residual", "MISSING", "key/manual absent"),
              ("ELRAPP ledger, real fleet", "MISSING", "pilot-gated")]

    # ---- refined map: coastline flood-fill land mask ----
    def land_mask(GW=700, GH=560):
        gm = np.zeros((GH, GW), dtype=np.uint8)
        for c in coasts:
            for i in range(len(c)-1):
                (x1, y1), (x2, y2) = c[i], c[i+1]
                n = max(2, int(max(abs(x2-x1)/(VIEW[1]-VIEW[0])*GW, abs(y2-y1)/(VIEW[3]-VIEW[2])*GH)*2))
                for k in range(n+1):
                    gx = int((x1+(x2-x1)*k/n-VIEW[0])/(VIEW[1]-VIEW[0])*GW)
                    gy = int((y1+(y2-y1)*k/n-VIEW[2])/(VIEW[3]-VIEW[2])*GH)
                    if 0 <= gx < GW and 0 <= gy < GH: gm[gy, gx] = 1
        gm2 = gm.copy()
        gm2[1:, :] |= gm[:-1, :]; gm2[:-1, :] |= gm[1:, :]
        gm2[:, 1:] |= gm[:, :-1]; gm2[:, :-1] |= gm[:, 1:]; gm = gm2
        sea = np.zeros_like(gm); dq = deque()
        for y in range(GH):  # west border seed (coastal places; east/south may be land)
            if not gm[y, 0] and not sea[y, 0]: sea[y, 0] = 1; dq.append((y, 0))
        while dq:
            y, x = dq.popleft()
            for dy, dx in ((1,0),(-1,0),(0,1),(0,-1)):
                ny, nx = y+dy, x+dx
                if 0 <= ny < GH and 0 <= nx < GW and not gm[ny, nx] and not sea[ny, nx]:
                    sea[ny, nx] = 1; dq.append((ny, nx))
        return sea
    sea = land_mask() if coasts else np.zeros((560, 700), dtype=np.uint8)

    def draw_map(ax, dark=True):
        ax.set_xlim(VIEW[0], VIEW[1]); ax.set_ylim(VIEW[2], VIEW[3])
        ax.set_aspect(1/math.cos(math.radians(LAT))); ax.set_xticks([]); ax.set_yticks([])
        land_c = "#1a2733" if dark else "#24211D"; sea_c = "#0a3049" if dark else "#22383B"
        img = np.zeros((*sea.shape, 3))
        def rgb(h): return [int(h[i:i+2], 16)/255 for i in (1, 3, 5)]
        img[:] = rgb(land_c); img[sea == 1] = rgb(sea_c)
        ax.imshow(img, extent=[VIEW[0], VIEW[1], VIEW[2], VIEW[3]], origin="lower", zorder=0, aspect="auto")
        LU = {"farmland":"#23301f","grass":"#1d2f24","forest":"#17301f","wood":"#17301f",
              "residential":"#1b2430","industrial":"#26222c","wetland":"#17333a"}
        lu = [l for l in landuses if len(l["geom"]) > 2]
        if lu: ax.add_collection(PatchCollection([MplPoly(l["geom"], closed=True) for l in lu],
                fc=[LU.get(l["kind"], "#1a2733") for l in lu], ec="none", alpha=.85, zorder=1))
        wa = [w for w in waters if len(w) > 2]
        if wa: ax.add_collection(PatchCollection([MplPoly(w, closed=True) for w in wa],
                fc="#16405c", ec="#2b6a94", lw=.4, zorder=2))
        for c in coasts: ax.plot([p[0] for p in c], [p[1] for p in c], color="#3d7ea6", lw=.7, zorder=3)
        bk = [b for b in buildings if b["height_m"]]; bu = [b for b in buildings if not b["height_m"]]
        if bu: ax.add_collection(PatchCollection([MplPoly(b["geom"], closed=True) for b in bu if len(b["geom"]) > 2],
                fc="#8fa5b5" if dark else "#E8DFD0", ec="none", alpha=.35, zorder=4))
        if bk: ax.add_collection(PatchCollection([MplPoly(b["geom"], closed=True) for b in bk if len(b["geom"]) > 2],
                fc="#ffb454", ec="none", alpha=.9, zorder=5))
        def ramp(s): return "#f87171" if s >= 60 else "#ffb454" if s >= 40 else "#4ade80" if s >= 25 else "#5b7a8c"
        # inner lanes first (visible, not buried under main): ped dotted violet, inner-vehicle by inner_score
        ped = [e for e in edges if e["lane_kind"]=="inner_pedestrian"]
        if ped: ax.add_collection(LineCollection([[(p[1],p[0]) for p in e["geom"]] for e in ped],
                colors=["#c084fc" if (e["inner_score"] or 0)>=35 else "#7e6a9e" for e in ped],
                linewidths=[.9 if (e["inner_score"] or 0)>=35 else .45 for e in ped], linestyles=":", zorder=6))
        inn = [e for e in edges if e["lane_kind"]=="inner_vehicle"]
        if inn: ax.add_collection(LineCollection([[(p[1],p[0]) for p in e["geom"]] for e in inn],
                colors=[ramp(e["inner_score"] or 0) for e in inn],
                linewidths=[1.1 if (e["inner_score"] or 0)>=40 else .6 for e in inn], zorder=6))
        mn = [e for e in edges if e["lane_kind"]=="main"]
        ax.add_collection(LineCollection([[(p[1],p[0]) for p in e["geom"]] for e in mn],
                colors=[ramp(e["score"]) for e in mn],
                linewidths=[1.8 if e["score"]>=40 else .8 for e in mn], zorder=7))
        for li in range(len(opt_r)-1):
            src, dst = snapped[opt_r[li]], snapped[opt_r[li+1]]
            dist = {src: 0}; par = {}; pq = [(0, src)]
            while pq:
                d, u = heapq.heappop(pq)
                if u == dst: break
                if d > dist.get(u, 1e18): continue
                for v, w in adj[u]:
                    nd = d + w
                    if nd < dist.get(v, 1e18): dist[v] = nd; par[v] = u; heapq.heappush(pq, (nd, v))
            if dst in par or dst == src:
                path, cur = [dst], dst
                while cur != src: cur = par[cur]; path.append(cur)
                path.reverse()
                ax.plot([p[1] for p in path], [p[0] for p in path], color="#38d6e8", lw=.65, ls="--", alpha=.5, zorder=7)
            else:  # disconnected component: labelled proxy leg
                ax.plot([nodes[opt_r[li]][1], nodes[opt_r[li+1]][1]],
                        [nodes[opt_r[li]][0], nodes[opt_r[li+1]][0]], color="#ffb454", lw=1.0, ls=":", zorder=7)
        for i, e in enumerate(top[:5], 1):
            if not (VIEW[0] < e["centroid"][1] < VIEW[1] and VIEW[2] < e["centroid"][0] < VIEW[3]): continue
            ax.scatter([e["centroid"][1]], [e["centroid"][0]], s=90, fc="#f87171", ec="white", zorder=8)
            ax.text(e["centroid"][1], e["centroid"][0], str(i), color="white", fontsize=7,
                    ha="center", va="center", weight="bold", zorder=9)
        seen = []
        for p in sorted([q for q in places if VIEW[0]+.01 < q["lon"] < VIEW[1]-.02 and VIEW[2]+.005 < q["lat"] < VIEW[3]-.005], key=lambda p: -len(p["name"]))[:14]:
            if any(abs(p["lon"]-q[0]) < .02 and abs(p["lat"]-q[1]) < .008 for q in seen): continue
            seen.append((p["lon"], p["lat"]))
            ax.text(p["lon"], p["lat"], p["name"], color="#d9e6f0" if dark else "#E8DFD0",
                    fontsize=7.5, ha="center", zorder=9)
        _nx=VIEW[1]-(VIEW[1]-VIEW[0])*.025; _ny=VIEW[3]-(VIEW[3]-VIEW[2])*.03
        ax.annotate("", xy=(_nx,_ny), xytext=(_nx,_ny-(VIEW[3]-VIEW[2])*.045),
                    arrowprops=dict(color="white", lw=1.2), zorder=9)
        ax.text(_nx, _ny+(VIEW[3]-VIEW[2])*.012, "N", color="white", fontsize=9, ha="center", weight="bold", zorder=9)
        km2 = 2/(111.32*math.cos(math.radians(LAT)))
        _sx=VIEW[0]+(VIEW[1]-VIEW[0])*.03; _sy=VIEW[2]+(VIEW[3]-VIEW[2])*.035
        ax.plot([_sx,_sx+km2], [_sy]*2, color="white", lw=2.5, zorder=9)
        ax.text(_sx+km2/2, _sy+(VIEW[3]-VIEW[2])*.018, "2 km", color="white", fontsize=7, ha="center",
                family="DejaVu Sans Mono", zorder=9)

    # ---- telemetry plate ----
    BG, PANEL, EDGE, TXT, MUT = "#0a0e12", "#10161d", "#263442", "#d9e6f0", "#8fa5b5"
    CY, AM, GR, RD = "#38d6e8", "#ffb454", "#4ade80", "#f87171"
    fig = plt.figure(figsize=(16, 10), dpi=200); fig.patch.set_facecolor(BG)
    def panel(rect, title):
        ax = fig.add_axes(rect); ax.set_facecolor(PANEL); ax.set_xticks([]); ax.set_yticks([])
        for s in ax.spines.values(): s.set_color(EDGE)
        ax.set_xlim(0, 100); ax.set_ylim(0, 100)
        ax.add_patch(Rectangle((0, 92), 100, 8, fc="#16202a", ec="none"))
        ax.text(2, 96, title, color=CY, fontsize=10, weight="bold", va="center", family="DejaVu Sans Mono")
        return ax
    def lines(ax, rows, y=88, dy=5.6, fs=8):
        for i, (txt, col) in enumerate(rows):
            ax.text(2, y-i*dy, txt, color=col, fontsize=fs, va="center", family="DejaVu Sans Mono")
    axh = fig.add_axes([.008, .945, .984, .048]); axh.axis("off"); axh.set_xlim(0, 100); axh.set_ylim(0, 10)
    axh.add_patch(Rectangle((0, 0), 100, 10, fc="#16202a", ec=EDGE))
    axh.text(1, 5, f"{a.place.upper()} TELEMETRY GIS · OSM+NVDB PER-EDGE · SOLVED ROUTE · SALTING READINESS",
             color=TXT, fontsize=12.5, weight="bold", va="center", family="DejaVu Sans Mono")
    axh.text(99, 5, verdict, color=GR if "NO" in verdict else AM, fontsize=11, weight="bold",
             va="center", ha="right", family="DejaVu Sans Mono")
    axm = fig.add_axes([.008, .075, .575, .862]); draw_map(axm, dark=True)
    for s in axm.spines.values(): s.set_color(EDGE)
    p1 = panel([.59, .695, .402, .245], "01 TRUE CONDITIONS + TRIGGERS (MET LIVE)")
    rows = [(f"now {T:.1f}C RH{RH:.0f}% wind {WIND:.1f}m/s 24h {min(temps):.1f}..{max(temps):.1f}C precip {precip:.1f}mm", TXT)]
    for name, val, hit in triggers:
        rows.append((f"{'HIT ' if hit else 'MISS' if hit is False else '????'} {name}: {val}",
                     AM if hit else GR if hit is False else RD))
    lines(p1, rows, dy=6.2, fs=7.8)
    p2 = panel([.59, .475, .402, .21], "02 TOP EDGES MAIN + INNER LANES (V3)")
    rows = [(" # score road            AADT  acc win br  km/h  len  DTM", MUT)]
    for i, e in enumerate(top[:5], 1):
        nm = (f"{e['ref'] or ''} {e['name'] or e['highway']}").strip()[:20]
        rows.append((f"{i:2} {e['score']:5.1f} {nm:20} {e['aadt_max']:6} {e['accidents']:4} {e['acc_winter']:3} "
                     f"{e['bridges_nvdb']:2} {e['speed_nvdb']:4} {e['length_m']/1000:4.1f} "
                     f"{e['height_m'] if e['height_m'] is not None else '-'}", TXT))
    rows.append(("inner-vehicle (residential/service) inner_score:", CY))
    for e in top_inner[:3]:
        rows.append((f"  {e['inner_score']:5.1f} {(e['name'] or e['highway'])[:22]:22} {e['highway']:12} acc{e['accidents']} {e['length_m']:.0f}m", TXT))
    rows.append(("pedestrian lanes = streeing candidates (dotted violet):", CY))
    for e in top_ped[:2]:
        rows.append((f"  {e['inner_score']:5.1f} {(e['name'] or e['highway'])[:22]:22} {e['highway']:12} {e['length_m']:.0f}m", TXT))
    lines(p2, rows, dy=5.4, fs=7.4)
    p3 = panel([.59, .255, .402, .21], "03 PARAMS FETCHED / PARTIAL / MISSING")
    lines(p3, [(f"{st:8} {nm:26} {note}", GR if st == "FETCHED" else AM if st in ("PARTIAL","DERIVED","SCENARIO") else RD)
               for nm, st, note in params], dy=5.0, fs=7.4)
    p4 = panel([.59, .075, .402, .17], "04 SOLVER + REFERENCES (SCENARIO)")
    lines(p4, [(f"{method}: {solver['nn_km']}->{solver['opt_km']} km, cost {solver['nn_cost_nok_event']}->{solver['opt_cost_nok_event']} NOK/event", CY),
               (f"scenario saving {solver['scenario_saving_nok_event']} NOK/event UNVERIFIED saving_verified=null", AM),
               (solver["assumptions"], MUT), (solver["depot"], MUT),
               ("OSM ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0", MUT),
               (f"fetched {NOWS[:19]}Z kommune {a.kommune} bbox {BBOX} readiness NOT dispatch", MUT)], dy=8, fs=7.6)
    fig.savefig(f"{a.out}/{slug}-telemetry.png", facecolor=BG); plt.close(fig)

    # ---- Abhinav poster (same numbers) ----
    CHAR, CREAM, MUT2, TERRA = "#1C1A19", "#E8DFD0", "#A89E90", "#D4835C"
    fig = plt.figure(figsize=(14.4, 18), dpi=200); fig.patch.set_facecolor(CHAR)
    h = fig.add_axes([.055, .935, .89, .055]); h.axis("off"); h.set_xlim(0, 100); h.set_ylim(0, 100)
    for i, (c, lab) in enumerate([("#9DB886","sage clear"),("#D4A530","amber watch"),("#C45545","red first"),
                                  (TERRA,"terracotta"),("#5A7A7A","slate water")]):
        h.add_patch(Rectangle((i*17.2, 66), 15.5, 22, fc=c, ec="none"))
        h.text(i*17.2, 52, c.upper(), fontsize=6.5, color=MUT2, family="DejaVu Sans Mono")
        h.text(i*17.2, 34, lab, fontsize=6.5, color=MUT2)
    h.text(100, 88, f"{a.place.upper()} · {a.kommune} · CENTRAL BBOX", fontsize=7.5, color=MUT2,
           ha="right", family="DejaVu Sans Mono")
    h.text(100, 68, f"FETCHED {NOWS[:16]} UTC", fontsize=7.5, color=MUT2, ha="right", family="DejaVu Sans Mono")
    h.text(0, 14, "where should the salt go first", fontsize=13, color=CREAM, style="italic", family="DejaVu Serif")
    h.text(100, 14, f"{len(edges):,} edges · {stats['buildings']:,} buildings", fontsize=8, color=MUT2,
           ha="right", family="DejaVu Sans Mono")
    m = fig.add_axes([.055, .405, .89, .515]); draw_map(m, dark=False)
    t = fig.add_axes([.055, .045, .89, .34]); t.axis("off"); t.set_xlim(0, 100); t.set_ylim(0, 100)
    t.text(0, 96, f"{T:.1f}°C · {verdict}", fontsize=11, color=TERRA, family="DejaVu Sans Mono", weight="bold")
    for i, e in enumerate(top[:5], 1):
        nm = (f"{e['ref'] or ''} {e['name'] or e['highway']}").strip()
        t.text(0, 86-i*9, f"{i}  {e['score']:.1f}  {nm}  ·  AADT {e['aadt_max']:,}  ·  acc {e['accidents']}  ·  {e['length_m']/1000:.1f} km",
               fontsize=10.5, color=CREAM, family="DejaVu Sans Mono")
    t.text(0, 34, f"solved: {solver['nn_km']} → {solver['opt_km']} km · scenario saving "
                  f"{solver['scenario_saving_nok_event']} NOK/event, unverified", fontsize=10, color=CREAM, family="DejaVu Sans Mono")
    t.text(0, 24, a.place.upper(), fontsize=44, color=CREAM, weight="bold", family="DejaVu Sans")
    t.text(0, 10, "SALTING READINESS · OSM ODbL · NVDB NLOD · MET CC BY 4.0 · NOT DISPATCH",
           fontsize=7.5, color=MUT2, family="DejaVu Sans Mono")
    t.text(0, 3, f"fetched {NOWS[:19]}Z · DATEX road-surface UNKNOWN · heights known-only, never invented",
           fontsize=7.5, color=MUT2, family="DejaVu Sans Mono")
    fig.savefig(f"{a.out}/{slug}-abhinav.png", facecolor=CHAR); plt.close(fig)

    out = {"place": a.place, "kommune": a.kommune, "bbox": BBOX, "fetched_utc": NOWS,
           "verdict": verdict, "met": {"T": T, "RH": RH, "wind": WIND, "min24": min(temps),
           "precip24": precip, "dew": round(dew, 1)}, "stats": stats, "join": join,
           "top_edges": [{k: e[k] for k in ("osm_id","ref","name","highway","score","aadt_max",
                          "accidents","acc_winter","bridges_nvdb","speed_nvdb","length_m","height_m","centroid")}
                         for e in top],
           "top_inner_vehicle": [{k:e[k] for k in ("osm_id","name","highway","inner_score","accidents","length_m","centroid")} for e in top_inner],
           "top_pedestrian_lanes": [{k:e[k] for k in ("osm_id","name","highway","inner_score","length_m","centroid")} for e in top_ped],
           "by_highway_class": by_class, "solver": solver, "provenance": prov}
    json.dump(out, open(f"{a.out}/{slug}-data.json", "w"), indent=1, ensure_ascii=False)
    feats = [{"type": "Feature", "properties": {"layer": "road_edge", "osm_id": e["osm_id"],
              "ref": e["ref"], "name": e["name"], "highway": e["highway"], "lane_kind": e["lane_kind"],
              "score": e["score"], "inner_score": e["inner_score"], "aadt_max": e["aadt_max"],
              "accidents": e["accidents"], "length_m": e["length_m"]},
              "geometry": {"type": "LineString", "coordinates": [[p[1], p[0]] for p in e["geom"]]}} for e in edges]
    feats += [{"type": "Feature", "properties": {"layer": "building", "height_m": b["height_m"],
               "height_source": b["height_source"]},
               "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in b["geom"]]]}}
              for b in buildings if len(b["geom"]) > 2]
    json.dump({"type": "FeatureCollection", "features": feats},
              open(f"{a.out}/{slug}.geojson", "w"), ensure_ascii=False)
    print(json.dumps({"verdict": verdict, "top": out["top_edges"][:3], "solver": solver}, indent=1))

if __name__ == "__main__":
    main()
