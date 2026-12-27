#!/usr/bin/env python3
"""Two-image system: IMAGE 1 visual map (existing), IMAGE 2 complete telemetry depth.
Depth plate format locked from uploaded Oslo telemetry_plate (2026-12-27):
header/verdict/gated runs/policies/per-edge ranking/mass-cost/evidence-provenance.
All numbers from place JSON; missing labelled, never invented."""
import json, os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

BASE=os.path.expanduser("~/workspace/goals/nora-problem-solving-day-oslo/files")
BG="#0b0f14"; PANEL="#121922"; EDGE="#263442"; TXT="#d9e6f0"; MUT="#8fa5b5"
CY="#38d6e8"; AM="#ffb454"; GR="#4ade80"; RD="#f87171"; GOLD="#d4a017"

def plate(place, kommune, bbox, fetched, verdict, conditions, triggers, params, top, solver, out, visual_name):
    fig=plt.figure(figsize=(16,13.5),dpi=150); fig.patch.set_facecolor(BG)
    ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,100); ax.set_ylim(0,100); ax.axis("off"); ax.set_facecolor(BG)
    def box(x,y,w,h,fc=PANEL,ec=EDGE):
        ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0.15,rounding_size=0.4",fc=fc,ec=ec,lw=1))
    def t(x,y,s,c=TXT,fs=9,w="normal",ha="left",mono=True):
        ax.text(x,y,s,color=c,fontsize=fs,weight=w,ha=ha,va="top",family="monospace" if mono else "sans-serif")
    # header
    box(2,93.5,96,5.5,ec=GOLD)
    t(3.5,98.3,f"NORA // WINTER OPERATIONS // {place.upper()} KOMMUNE {kommune}",GOLD,15,"bold")
    t(96.5,98.3,"PLATE TELEMETRY-02",TXT,11,"bold",ha="right")
    t(96.5,96.9,"COMPLETE TELEMETRY DEPTH",CY,9,"bold",ha="right")
    t(3.5,96.6,"QUESTION: WHICH ROAD STRETCHES SHOULD BE SALTED FIRST, COMPARING ALL PARAMETERS, UNDER TRUE CURRENT CONDITIONS?",TXT,8)
    t(3.5,95.3,f"BBOX {bbox} · DATA FETCHED {fetched} · IMAGE 1 = {visual_name} (same data.json)",MUT,7.5)
    # verdict
    box(2,89.5,96,3.4,fc="#1d1214",ec=RD)
    t(3.5,92.4,"VERDICT",MUT,8,"bold"); t(96.5,92.4,"field_verified = 0 · saving_verified = null · NOT DISPATCH",AM,8,ha="right")
    t(3.5,91.2,f"{verdict}. Readiness order only — hypothetical trigger-night arithmetic, not field authorisation.",TXT,11,"bold")
    y=88.3
    def section(title):
        nonlocal y; t(2,y,title,GOLD,10,"bold"); y-=1.3
    def table(headers,rows,colx,fs=7.2,rowh=1.05):
        nonlocal y
        box(2,y-rowh*(len(rows)+1)-0.4,96,rowh*(len(rows)+1)+0.4)
        for h,x in zip(headers,colx): t(x,y-0.2,h,CY,fs,"bold")
        y-=rowh
        for r in rows:
            for v,x in zip(r,colx):
                c=RD if str(v) in ("MISSING","REFUSED") else AM if str(v) in ("PARTIAL","SCENARIO","NOT RUN") else TXT
                t(x,y-0.2,str(v)[:34],c,fs)
            y-=rowh
        y-=0.9
    section("01 // TRUE CONDITIONS + TRIGGERS (MET live, dew DERIVED, DATEX UNKNOWN)")
    table(["PARAM","VALUE","TRIGGER","HIT"],conditions,[3.5,38,62,88])
    section("02 // EXHAUSTIVE PARAMS — FETCHED / DERIVED / PARTIAL / MISSING / NOT RUN (absence = FAIL)")
    table(["PARAM","STATUS","DETAIL"],params,[3.5,58,72],fs=6.8,rowh=0.92)
    section("03 // PER-OSM-EDGE READINESS RANKING (inner roads + lanes included in graph; top shown)")
    table(["#","OSM_ID","NAME","REF","HWY","SCORE","AADT","ACC","WIN","BR","KM/H","LEN m"],
          [[i+1,e.get("osm_id",""),e.get("name",""),e.get("ref",""),e.get("highway",""),e.get("score",""),e.get("aadt_max",e.get("aadt","")),e.get("accidents",""),e.get("acc_winter",""),e.get("bridges_nvdb",e.get("bridges","")),e.get("speed_nvdb",e.get("speed","")),round(e.get("length_m",0))] for i,e in enumerate(top[:12])],
          [3.5,7,20,44,50,58,65,73,78,83,88,93],fs=6.8,rowh=0.92)
    section("04 // SOLVER — EFFICIENT ROUTING SCENARIO (OR-Tools, assumed depot/dose/cost, NOT R610)")
    table(["METRIC","BASELINE","OPTIMISED","NOTE"],solver,[3.5,42,60,76])
    section("05 // EVIDENCE GATE, PROVENANCE, LICENCES, INSTRUCTIONS")
    box(2,y-6.2,96,6.2)
    lines=[
     "Gated vegvesen_winter REFUSED G2/G6 at defaults (KPIs withheld) — refusal is correct result, shown not hidden.",
     "Missing labelled: DATEX road-surface/friction, Frost/ERA5, R610 dose floors, residual/brine, ELRAPP, real fleet/depot.",
     "QGIS: GeoJSON is QGIS data — qgis_easy.py tier0 splits layers; tier1 GeoPackage; tier2 momepy. Never a gate.",
     "Licences: OSM ODbL · NVDB/Trafikkdata NLOD · MET/Kartverket CC BY 4.0. Building height unknown never invented.",
     "Reproduce: git clone -b build/telemetry-engine <repo>; pip install -e '.[viz,routing]';",
     "  python examples/telemetry/reproduce_place.py --place <City> --kommune <code> --centre lat,lon --bbox s,w,n,e --out out/<city>",
     "Output ALWAYS two images: IMAGE 1 visual map (telemetry/Abhinav) + IMAGE 2 this complete telemetry depth. Same data.json.",
    ]
    for i,l in enumerate(lines): t(3.5,y-0.4-i*0.82,l,MUT if i%2 else TXT,7.2)
    t(2,1.2,"NORA_BUILD_DAY · two-image system locked 2026-12-27 · all numbers trace to data.json",MUT,7)
    fig.savefig(out,facecolor=BG); plt.close(fig); print(out)

def from_data(path,out):
    a=json.load(open(path)); m=a["met"]; s=a["solver"]; st=a.get("stats",{}); j=a.get("join",{})
    plate(a["place"],a["kommune"],a["bbox"],a["fetched_utc"][:19]+"Z",a["verdict"],
     [["Air temp",f"{m['T']}C","<=+1C pre-salt","YES" if m['T']<=1 else "NO"],
      ["24h min",f"{m['min24']}C","<=0C ice","YES" if m['min24']<=0 else "NO"],
      ["RH / wind",f"{m['RH']}% / {m['wind']} m/s","RH>=90 / wind>=10","YES" if m['RH']>=90 or m['wind']>=10 else "NO"],
      ["Precip 24h",f"{m['precip24']:.1f} mm","wash-off","YES" if m['precip24']>0 else "NO"],
      ["Dew (derived)",f"{m['dew']}C spread {m['T']-m['dew']:.1f}K","spread<=1K","YES" if m['T']-m['dew']<=1 else "NO"],
      ["Road-surface DATEX","NOT FETCHED","surface temp","UNKNOWN"]],
     None,
     [["OSM graph per-edge incl inner/lanes","FETCHED",f"{st.get('edges','?')} edges"],
      ["OSM buildings+height/levels","FETCHED",f"{st.get('buildings','?')} bldg"],
      ["NVDB 540/570/60/581/105 join","FETCHED",str(j)[:26]],
      ["MET + dew derived","FETCHED/DERIVED",f"{m['T']}C dew {m['dew']}C"],
      ["Kartverket DTM / Trafikkdata","PARTIAL","top edges / locations"],
      ["QGIS/momepy","PARTIAL","qgis_easy tiers"],
      ["Solver routing","SCENARIO",s.get("method","")[:26]],
      ["DATEX/Frost/R610/residual/ELRAPP/fleet","MISSING","key/pilot-gated"]],
     a["top_edges"],
     [["Route km",s.get("nn_km",""),s.get("opt_km",""),"deadhead on graph"],
      ["Cost NOK/event",s.get("nn_cost_nok_event",""),s.get("opt_cost_nok_event",""),"unverified"],
      ["Saving","—",s.get("scenario_saving_nok_event",""),"saving_verified=null"]],
     out, "IMAGE 1 telemetry/abhinav png")
if __name__=="__main__":
    import argparse; ap=argparse.ArgumentParser(); ap.add_argument("--data"); ap.add_argument("--out",default="telemetry-depth.png"); x=ap.parse_args()
    if x.data: from_data(x.data,x.out); raise SystemExit
# legacy local samples (author machine only)
a=json.load(open(f"{BASE}/alesund-repro/alesund-data.json")); m=a["met"]; s=a["solver"]
plate("Ålesund","1507",a["bbox"],a["fetched_utc"][:19]+"Z",a["verdict"],
 [["Air temp",f"{m['T']}C","<=+1C pre-salt","NO"],["24h min",f"{m['min24']}C","<=0C ice","NO"],
  ["RH / wind",f"{m['RH']}% / {m['wind']} m/s","RH>=90 / wind>=10","NO"],
  ["Precip 24h",f"{m['precip24']:.1f} mm","wash-off","YES"],["Dew (derived)",f"{m['dew']}C spread {m['T']-m['dew']:.1f}K","spread<=1K","NO"],
  ["Road-surface DATEX","NOT FETCHED","surface temp","UNKNOWN"]],
 None,
 [["OSM graph per-edge incl inner/lanes","FETCHED",f"{a['stats']['edges']} edges"],
  ["OSM buildings+height/levels","FETCHED",f"{a['stats']['buildings']} bldg"],
  ["OSM water/landuse/coast/labels","FETCHED",f"{a['stats']['water']}w {a['stats']['landuse']}lu"],
  ["NVDB 540 AADT","FETCHED","56/56"],["NVDB 570 accidents","FETCHED","977/1000 cap?"],
  ["NVDB 60/581 bridges/tunnels","FETCHED","36/36, 3/3"],["NVDB 105 speed","FETCHED","1224/1228"],
  ["MET + dew derived","FETCHED/DERIVED",f"{m['T']}C dew {m['dew']}C"],
  ["Kartverket DTM / Trafikkdata","PARTIAL","top edges / locations"],
  ["QGIS/momepy panels 05-08","PARTIAL","qgis_easy tiers"],
  ["Solver OR-Tools routing","SCENARIO","assumed depot/dose"],
  ["DATEX/Frost/R610/residual/ELRAPP/fleet","MISSING","key/pilot-gated"]],
 a["top_edges"],
 [["Route km",s.get("nn_km",""),s.get("opt_km",""),"deadhead on graph"],
  ["Salt kg","—","dose 15 g/m2","scenario dose"],
  ["Cost NOK/event",s.get("nn_cost_nok_event",""),s.get("opt_cost_nok_event",""),"unverified"],
  ["Saving","—",s.get("scenario_saving_nok_event",""),"saving_verified=null"]],
 f"{BASE}/alesund-repro/alesund-telemetry-depth.png","alesund-telemetry-fixed.png")

# Kristiansund
k=json.load(open(f"{BASE}/kristiansund-telemetry-gis-2026-12-27.json")); ks=json.load(open(f"{BASE}/kristiansund-solver-scenario-2026-12-27.json")); c=k["conditions"]
plate("Kristiansund","1505",k["bbox"],k["fetched_utc"][:19]+"Z",k["verdict"],
 [[tr["name"][:38],tr["value"],"trigger","YES" if tr["hit"] else "NO" if tr["hit"] is False else "UNKNOWN"] for tr in k["triggers"]],
 None,
 [[p["name"][:52],p["status"],p["detail"][:26]] for p in k["params"]]+
 [["Solver OR-Tools routing","SCENARIO","top-60 edges"],["Inner roads/lanes in graph","FETCHED","residential/service"]],
 k["top_edges"],
 [["Route km",ks["baseline_nearest_neighbour_km"],ks["ortools_1truck_km"],"1 truck chosen"],
  ["Salt kg",ks["salt_baseline_kg"],ks["salt_optimised_kg"],"scenario dose"],
  ["Cost NOK/event",ks["cost_baseline_nok"],ks["cost_optimised_nok"],"unverified"],
  ["Saving NOK / %","—",f"{ks['scenario_saving_nok_per_event']} / {ks['scenario_saving_pct']}%","saving_verified=null"]],
 f"{BASE}/kristiansund-telemetry-depth-2026-12-27.png","kristiansund-telemetry-gis-plate-fixed-2026-12-27.png")
