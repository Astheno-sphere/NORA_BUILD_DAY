#!/usr/bin/env python3
"""Kristiansund telemetry v2 — Abhinav poster system applied to identity-locked data.
Data unchanged from kristiansund-telemetry-gis-2026-12-27.{json,geojson} (fetched 2026-12-27T00:32Z).
Charcoal #1C1A19, cream #E8DFD0, one accent terracotta #D4835C, sage/amber/red score ramp.
Portrait 4:5, palette strip, kicker, hero map, tables, title at bottom."""
import json, os, html
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection, PolyCollection
from matplotlib.patches import Rectangle, FancyBboxPatch, Circle
import matplotlib.font_manager as fm

OUT=os.path.dirname(os.path.abspath(__file__))
D=json.load(open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.json"))
G=json.load(open(f"{OUT}/kristiansund-telemetry-gis-2026-12-27.geojson"))
BG="#1C1A19"; CREAM="#E8DFD0"; MUT="#A89E90"; TERRA="#D4835C"; AMBER="#D4A530"
SAGE="#9DB886"; RED="#C45545"; TEAL="#5A7A7A"; SLATE="#4A6A6A"; LAND="#24211D"; WATER="#22383B"
VIEW=(7.66,7.83,63.085,63.15)
feats=G["features"]
def kind(f): return f["properties"].get("kind") or f["properties"].get("layer") or ""
from collections import Counter
print(Counter(kind(f) for f in feats))
print(feats[0]["properties"])

fig=plt.figure(figsize=(14.4,18),dpi=200); fig.patch.set_facecolor(BG)
def ax(rect):
    a=fig.add_axes(rect); a.set_facecolor(BG); a.axis("off"); return a
def txt(a,x,y,s,size=10,color=CREAM,weight="normal",ha="left",va="top",style="normal",family="DejaVu Sans",ls=0):
    a.text(x,y,s,fontsize=size,color=color,weight=weight,ha=ha,va=va,style=style,family=family,linespacing=1.35)

# --- header: palette strip + kicker + metadata
h=ax([0.055,0.935,0.89,0.055]); h.set_xlim(0,100); h.set_ylim(0,100)
chips=[(SAGE,"sage · clear"),(AMBER,"amber · watch"),(RED,"red · first"),(TERRA,"terracotta · selected"),(TEAL,"slate · water")]
for i,(c,lab) in enumerate(chips):
    x=i*17.2
    h.add_patch(FancyBboxPatch((x,66),15.5,22,boxstyle="round,pad=0.4,rounding_size=2",fc=c,ec="none"))
    txt(h,x,52,c.upper(),6.5,MUT,family="DejaVu Sans Mono")
    txt(h,x,34,lab,6.5,MUT)
txt(h,100,88,"KRISTIANSUND · 1505 · CENTRAL BBOX",7.5,MUT,ha="right",family="DejaVu Sans Mono")
txt(h,100,68,"FETCHED 2026-12-27 03:44 UTC",7.5,MUT,ha="right",family="DejaVu Sans Mono")
txt(h,0,14,"where should the salt go first",13,CREAM,style="italic",family="DejaVu Serif")
txt(h,100,14,"3,245 edges · 14,150 buildings fetched",8,MUT,ha="right",family="DejaVu Sans Mono")

# --- hero map
m=fig.add_axes([0.055,0.405,0.89,0.515]); m.set_facecolor(WATER)
m.set_xlim(VIEW[0],VIEW[1]); m.set_ylim(VIEW[2],VIEW[3])
m.set_aspect(1/0.5)  # ~1/cos(60)
m.set_xticks([]); m.set_yticks([])
for s in m.spines.values(): s.set_color(CREAM); s.set_alpha(.55); s.set_linewidth(.8)

landuse=[]; water=[]; bld=[]; bld_h=[]; roads={}; prim=[]
for f in feats:
    k=kind(f); g=f["geometry"]; p=f["properties"]
    if not g: continue
    polys=[]
    if g["type"]=="Polygon": polys=[g["coordinates"][0]]
    elif g["type"]=="MultiPolygon": polys=[c[0] for c in g["coordinates"]]
    lines=[]
    if g["type"]=="LineString": lines=[g["coordinates"]]
    elif g["type"]=="MultiLineString": lines=g["coordinates"]
    if k not in ("building","water","road_edge"): landuse+=polys
    elif k=="water": water+=polys
    elif k=="building":
        (bld_h if p.get("height_m") else bld).extend(polys)
    elif k=="road_edge":
        cls=p.get("highway") or p.get("class") or ""
        if cls in ("primary","trunk","motorway") or (p.get("score") or 0)>=40:
            for L in lines: prim.append((L,p.get("score") or 0))
        else:
            roads.setdefault(cls,[]).extend(lines)
# land base via landuse + big land rect under? sea is bg; landuse gives landmass texture
# coastline flood-fill land mask (OSM coastline, fetched/cached)
import requests, numpy as np
from collections import deque
cache=f"{OUT}/kristiansund-coastline-cache.json"
if os.path.exists(cache): coasts=json.load(open(cache))
else:
    q='[out:json][timeout:120];way["natural"="coastline"](63.06,7.62,63.16,7.85);out geom;'
    r=requests.post("https://overpass-api.de/api/interpreter",data={"data":q},
        headers={"User-Agent":"NORA_BUILD_DAY research"},timeout=180); r.raise_for_status()
    coasts=[[(g["lon"],g["lat"]) for g in e["geometry"]] for e in r.json()["elements"] if e.get("geometry")]
    json.dump(coasts,open(cache,"w"))
GW,GH=900,800; grid=np.zeros((GH,GW),dtype=np.uint8)
for c in coasts:
    for (x1,y1),(x2,y2) in zip(c,c[1:]):
        n=max(2,int(max(abs(x2-x1)/(VIEW[1]-VIEW[0])*GW,abs(y2-y1)/(VIEW[3]-VIEW[2])*GH)*2))
        for t in np.linspace(0,1,n):
            gx=int((x1+(x2-x1)*t-VIEW[0])/(VIEW[1]-VIEW[0])*GW); gy=int((y1+(y2-y1)*t-VIEW[2])/(VIEW[3]-VIEW[2])*GH)
            for dy in range(-2,3):
                for dx in range(-2,3):
                    if 0<=gx+dx<GW and 0<=gy+dy<GH: grid[gy+dy,gx+dx]=1
sea=np.zeros_like(grid); dq=deque()
# Kristiansund: sea seeded south+west borders only (north/east borders are land)
for gx in range(GW):
    gy=0
    if not grid[gy,gx] and not sea[gy,gx]: sea[gy,gx]=1; dq.append((gy,gx))
for gy in range(GH):
    gx=0
    if not grid[gy,gx] and not sea[gy,gx]: sea[gy,gx]=1; dq.append((gy,gx))
while dq:
    gy,gx=dq.popleft()
    for dy,dx in ((1,0),(-1,0),(0,1),(0,-1)):
        ny,nx=gy+dy,gx+dx
        if 0<=ny<GH and 0<=nx<GW and not grid[ny,nx] and not sea[ny,nx]: sea[ny,nx]=1; dq.append((ny,nx))
land=np.ma.masked_where(sea==1,np.ones_like(grid,dtype=float))
m.imshow(land,extent=[VIEW[0],VIEW[1],VIEW[2],VIEW[3]],origin="lower",
         cmap=matplotlib.colors.ListedColormap(["#2B2620"]),alpha=1,zorder=0,aspect="auto")
m.add_collection(PolyCollection(landuse,fc="#2A2721",ec="none",alpha=.95,zorder=1))
m.add_collection(PolyCollection(water,fc=WATER,ec=TEAL,lw=.3,alpha=.95,zorder=2))
m.add_collection(PolyCollection(bld,fc=CREAM,ec="none",alpha=.13,zorder=3))
m.add_collection(PolyCollection(bld_h,fc=AMBER,ec="none",alpha=.55,zorder=4))
for cls,lines in roads.items():
    lw={"secondary":.9,"tertiary":.55}.get(cls,.28)
    al={"secondary":.75,"tertiary":.5}.get(cls,.30)
    m.add_collection(LineCollection(lines,colors=CREAM,lw=lw,alpha=al,zorder=5))
for L,score in prim:
    c=RED if score>=70 else AMBER if score>=40 else CREAM
    m.plot([p[0] for p in L],[p[1] for p in L],color=c,lw=1.7,alpha=.95,zorder=6,solid_capstyle="round")
# top5 markers + callouts
tops=D["top_edges"][:5]
for i,e in enumerate(tops,1):
    lon,lat=e.get("lon"),e.get("lat")
    if lon is None and e.get("centroid"): lat,lon=e["centroid"]
    if lon is None: continue
    m.scatter([lon],[lat],s=210,c=TERRA,edgecolors=BG,lw=1.2,zorder=9)
    m.text(lon,lat,str(i),fontsize=8,weight="bold",color=BG,ha="center",va="center",zorder=10)
# place labels (few, manual from known centre — labels only, no data claim)
for name,lon,lat,sz in [("KRISTIANSUND",7.728,63.110,13),("Nordlandet",7.735,63.118,8),("Innlandet",7.700,63.102,8),("Frei",7.790,63.095,8),("Gomalandet",7.725,63.125,8),("Dale",7.775,63.128,8)]:
    m.text(lon,lat,name,fontsize=sz,weight="bold" if sz>10 else "normal",color=CREAM,ha="center",zorder=11,
           bbox=dict(fc=BG,alpha=.55,ec="none",pad=1.2))
# north + scale (2 km at lat60: dlon=2/(111.32*cos60)=0.0359)
m.annotate("",xy=(7.815,63.145),xytext=(7.815,63.138),arrowprops=dict(color=CREAM,lw=1.2))
m.text(7.815,63.147,"N",fontsize=10,weight="bold",color=CREAM,ha="center")
m.plot([7.675,7.675+0.04],[63.09,63.09],color=CREAM,lw=2.5)
m.text(7.675,63.092,"0        2 km",fontsize=7.5,color=CREAM,family="DejaVu Sans Mono")
m.text(7.668,63.146,"EPSG:4326 · buildings cream, height-known amber · score ≥70 red / ≥40 amber",
       fontsize=7.5,color=MUT,family="DejaVu Sans Mono",bbox=dict(fc=BG,alpha=.7,ec="none",pad=2))

# --- supporting panels: 3 columns
p=ax([0.055,0.185,0.89,0.205]); p.set_xlim(0,100); p.set_ylim(0,100)
def panel_title(x,title):
    txt(p,x,100,title,8.5,TERRA,weight="bold",family="DejaVu Sans Mono")
    p.plot([x,x+30],[94,94],color=CREAM,alpha=.4,lw=.7)
c=D["conditions"]
panel_title(0,"01 · TRUE CONDITIONS")
txt(p,0,88,f"{c['temp_c']:.1f}°C  RH {c['rh_pct']:.0f}%  wind {c['wind_ms']:.1f} m/s",10,CREAM,weight="bold",family="DejaVu Sans Mono")
txt(p,0,79,f"24h {c['min24_c']:.1f}–{c['max24_c']:.1f}°C · precip {c['precip24_mm']:.1f} mm\ndew {c['dew_c']:.1f}°C · spread {c['temp_c']-c['dew_c']:.1f} K (derived)",8,MUT,family="DejaVu Sans Mono")
y=64
for t in D["triggers"]:
    tag="TRIGGER" if t["hit"] else ("UNKNOWN" if t["hit"] is None else "clear")
    col=RED if t["hit"] else (AMBER if t["hit"] is None else SAGE)
    txt(p,0,y,tag,7,col,weight="bold",family="DejaVu Sans Mono")
    txt(p,11,y,f"{t['name'].split('(')[0].strip()}  {t['value']}",7.3,CREAM,family="DejaVu Sans Mono")
    y-=7.2

panel_title(36,"02 · FIRST EDGES, PER OSM EDGE")
y=88
txt(p,36,y,"#  ref / name            score   AADT    acc",7,MUT,family="DejaVu Sans Mono"); y-=8
for i,e in enumerate(D["top_edges"][:8],1):
    name=(e.get("ref") or "")+" "+(e.get("name") or "")
    txt(p,36,y,f"{i}  {name[:24]:24s} {e['score']:5.1f} {e.get('aadt_max',0):6,} {e.get('accidents',0):5}",7.3,CREAM,family="DejaVu Sans Mono")
    y-=7.2
txt(p,36,y-2,"score = .35 AADT + .20 acc + .15 class\n+ .12 bridge + .10 speed + .08 length\nreadiness order — NOT dispatch",7,MUT,family="DejaVu Sans Mono")

panel_title(70,"03 · PARAMS — FACTORED / MISSING")
y=88
for prm in D["params"]:
    col={"FETCHED":SAGE,"DERIVED":TEAL,"PARTIAL":AMBER,"MISSING":RED}[prm["status"]]
    txt(p,70,y,prm["status"][:4],7,col,weight="bold",family="DejaVu Sans Mono")
    txt(p,76,y,prm["name"][:34],7.1,CREAM,family="DejaVu Sans Mono")
    y-=5.4

# --- title block at bottom
t=ax([0.055,0.025,0.89,0.145]); t.set_xlim(0,100); t.set_ylim(0,100)
t.plot([0,100],[96,96],color=CREAM,alpha=.6,lw=.9)
txt(t,0,88,"SALTING",44,CREAM,weight="bold",family="DejaVu Sans")
txt(t,33,88,"READINESS",44,TERRA,weight="bold",family="DejaVu Sans")
txt(t,0,52,"No trigger tonight — 5.0°C over Kristiansund. When it drops, these edges go first.",13,CREAM,style="italic",family="DejaVu Serif")
txt(t,0,34,"Every number computed per OSM edge: NVDB AADT, accidents, bridges, speed joined to 3,245 edges;\n14,150 buildings fetched, height only where OSM knows it. DATEX road-surface temperature still unknown.",8.5,MUT)
txt(t,0,10,"Source: OSM Overpass (ODbL) · NVDB / Trafikkdata (NLOD) · MET / Kartverket (CC BY 4.0) · fetched 2026-12-27 03:44 UTC",7,MUT,family="DejaVu Sans Mono")
txt(t,100,10,"NORA · decision compiler",7,MUT,ha="right",family="DejaVu Sans Mono")

fig.savefig(f"{OUT}/kristiansund-telemetry-abhinav-v2-plate-2026-12-27.png",facecolor=BG)
print("saved plate")

# --- HTML twin (same system, tables + plate map, offline)
def rows(items): return "".join(items)
trig=rows(f"<tr><td class='{'hit' if x['hit'] else 'unk' if x['hit'] is None else 'clear'}'>"
          f"{'TRIGGER' if x['hit'] else 'UNKNOWN' if x['hit'] is None else 'clear'}</td><td>{html.escape(x['name'])}</td><td>{html.escape(str(x['value']))}</td></tr>" for x in D["triggers"])
top=rows(f"<tr><td>{i}</td><td>{html.escape((e.get('ref') or '')+' '+(e.get('name') or ''))}</td><td>{e['score']:.1f}</td><td>{e.get('aadt_max',0):,}</td><td>{e.get('accidents',0)}</td></tr>" for i,e in enumerate(D["top_edges"][:8],1))
par=rows(f"<tr><td class='{x['status'].lower()}'>{x['status']}</td><td>{html.escape(x['name'])}</td><td>{html.escape(x['detail'])}</td></tr>" for x in D["params"])
doc=f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Kristiansund — Salting Readiness</title>
<style>body{{background:{BG};color:{CREAM};font-family:Georgia,serif;margin:0;padding:4vw}}
.mono{{font-family:ui-monospace,monospace}} .kick{{font-style:italic;font-size:1.3rem}}
h1{{font-family:Helvetica,Arial,sans-serif;font-size:clamp(2.5rem,7vw,5.5rem);letter-spacing:-.02em;margin:.2em 0}}
h1 span{{color:{TERRA}}} img{{width:100%;border:1px solid #555}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:2rem;margin:2rem 0}}
h2{{font-family:ui-monospace,monospace;font-size:.85rem;color:{TERRA};letter-spacing:.12em}}
table{{border-collapse:collapse;width:100%;font-family:ui-monospace,monospace;font-size:.8rem}}
td{{padding:.35rem .5rem;border-bottom:1px solid #3a3632;text-align:left}}
.hit{{color:{RED};font-weight:bold}}.clear{{color:{SAGE}}}.unk,.partial{{color:{AMBER}}}
.fetched{{color:{SAGE}}}.derived{{color:{TEAL}}}.missing{{color:{RED}}}
.sub{{font-style:italic;font-size:1.25rem}} .mut{{color:{MUT};font-size:.85rem}}</style></head><body>
<div class="kick">where should the salt go first</div>
<div class="mono mut">KRISTIANSUND · 1505 · FETCHED 2026-12-27 03:44 UTC · 3,245 EDGES · 14,150 BUILDINGS FETCHED</div>
<img src="kristiansund-telemetry-abhinav-v2-plate-2026-12-27.png" alt="Kristiansund salting readiness plate">
<div class="grid"><section><h2>01 · TRUE CONDITIONS + TRIGGERS</h2>
<p class="mono">{c['temp_c']:.1f}°C · RH {c['rh_pct']:.0f}% · wind {c['wind_ms']:.1f} m/s · 24h {c['min24_c']:.1f}–{c['max24_c']:.1f}°C</p>
<table>{trig}</table></section>
<section><h2>02 · FIRST EDGES, PER OSM EDGE</h2><table>{top}</table>
<p class="mut">Readiness order — NOT dispatch.</p></section>
<section><h2>03 · PARAMS — FACTORED / MISSING</h2><table>{par}</table></section></div>
<hr><h1>SALTING <span>READINESS</span></h1>
<p class="sub">No trigger tonight — 5.0°C over Kristiansund. When it drops, these edges go first.</p>
<p class="mut mono">Source: OSM Overpass (ODbL) · NVDB/Trafikkdata (NLOD) · MET/Kartverket (CC BY 4.0)</p>
</body></html>"""
open(f"{OUT}/kristiansund-telemetry-abhinav-v2-2026-12-27.html","w").write(doc)
print("saved html")
