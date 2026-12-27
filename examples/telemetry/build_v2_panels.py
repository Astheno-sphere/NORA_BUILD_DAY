#!/usr/bin/env python3
"""Identity-lock v2: panels 05-08 from GPT winter machinery (b51f50b).
Place layer = real fetched JSON (27 Dec). Machinery = winter_lab scenario
(schematic demo network, synthetic weather) + salting_baseline synthetic
ledger. Labelled SCENARIO throughout; never dispatch, saving=null."""
import json, sys, os
sys.path.insert(0, "/tmp/nora-v2/src")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import numpy as np
import importlib.util
def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec); sys.modules[name] = m
    spec.loader.exec_module(m); return m
winter_run = _load("winter_lab", "/tmp/nora-v2/src/nbd/engines/winter_lab.py").run
salt_budget = _load("winter", "/tmp/nora-v2/src/nbd/engines/winter.py").salt_budget
# salting_baseline imports winter_evidence relatively; load with package context
import types
pkg = types.ModuleType("nbd.solutions"); pkg.__path__ = ["/tmp/nora-v2/src/nbd/solutions"]
sys.modules.setdefault("nbd", types.ModuleType("nbd")); sys.modules["nbd.solutions"] = pkg
we = _load("nbd.solutions.winter_evidence", "/tmp/nora-v2/src/nbd/solutions/winter_evidence.py")
sys.modules["nbd.solutions.winter_evidence"] = we
sb = _load("nbd.solutions.salting_baseline", "/tmp/nora-v2/src/nbd/solutions/salting_baseline.py")
synthetic_ledger, baseline_cells, before_after, SaltingParams = (
    sb.synthetic_ledger, sb.baseline_cells, sb.before_after, sb.SaltingParams)

F = os.path.expanduser("~/workspace/goals/nora-problem-solving-day-oslo/files")
RUN_ID = "vegvesen_winter-20261227-032342-722e"
BG, PANEL, LINE = "#0a0e12", "#10161d", "#263442"
TX, MUT, CY, AM, GR, RD = "#d9e6f0", "#8fa5b5", "#38d6e8", "#ffb454", "#4ade80", "#f87171"
plt.rcParams.update({"font.family": "DejaVu Sans Mono", "text.color": TX,
                     "axes.edgecolor": LINE, "axes.labelcolor": MUT,
                     "xtick.color": MUT, "ytick.color": MUT, "font.size": 9})

lab = winter_run({"failure_truck": 0, "failure_hour": 6})
runs = lab["runs"]; cfg = lab["config"]
ev = synthetic_ledger(); cells = baseline_cells(ev)
ba = before_after(ev, SaltingParams())
mass = salt_budget([sum(e[2] for e in lab["network"]["edges"])], cfg["width_m"],
                   cfg["dose"], cfg["residual"], 0.30)
mass = {k: float(v[0]) for k, v in mass.items()}

def panel(fig, x, y, w, h, title):
    ax = fig.add_axes([x, y, w, h]); ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")
    ax.add_patch(FancyBboxPatch((0, 0), 100, 100, boxstyle="round,pad=0.6",
                                fc=PANEL, ec=LINE, lw=1.2))
    ax.text(2, 95, title, fontsize=13, weight="bold", color=CY, va="top")
    return ax

def plate(place_file, slug):
    d = json.load(open(f"{F}/{place_file}"))
    top = d["top_edges"][0]; c = d["conditions"]
    fig = plt.figure(figsize=(16, 20), facecolor=BG)
    fig.text(0.03, 0.975, f"{d['place'].upper()} — SALTING DECISION MACHINERY  v2", fontsize=26, weight="bold")
    fig.text(0.03, 0.955, f"Panels 05–08 · GPT winter_lab + salting_baseline @ b51f50b · place layer fetched {d['fetched_utc'][:16]}Z",
             fontsize=11, color=MUT)
    # gate strip
    ax = fig.add_axes([0.03, 0.918, 0.94, 0.03]); ax.set_xlim(0, 100); ax.set_ylim(0, 10); ax.axis("off")
    ax.add_patch(FancyBboxPatch((0, 0), 100, 10, boxstyle="round,pad=0.3", fc="#2a1416", ec=RD))
    ax.text(1.5, 5, f"GATED RUN {RUN_ID}  REFUSED  G2_feasibility ✗  G6_straddle ✗  5/7 gates  KPIs WITHHELD  ·  "
            f"{d['verdict']}  {c['temp_c']}°C  RH {c['rh_pct']}%  wind {c['wind_ms']} m/s  ·  readiness NOT dispatch",
            fontsize=9, color="#fca5a5", va="center")
    fig.text(0.03, 0.905, f"Top readiness edge (real): {top.get('ref')} {top.get('name') or ''} score {top['score']} · "
             f"AADT {top['aadt_max']:,} · accidents {top['accidents']} (winter {top['acc_winter']}) · OSM {top['osm_id']}",
             fontsize=11, color=AM)
    # 05 POLICY LAB
    ax = panel(fig, 0.03, 0.655, 0.60, 0.235, "05  POLICY LAB — 8 dose policies  [SCENARIO]")
    ax.text(2, 88, "policy        salt kg   risk    NOK     missed  sens kg  frontier", fontsize=10, color=MUT, va="top")
    for i, r in enumerate(runs):
        y = 80 - i * 9.2
        col = GR if r["frontier"] else TX
        ax.text(2, y, f"{r['policy']:<13} {r['salt_kg']:7.0f} {r['risk']:7.0f} {r['nok']:7.0f} {r['missed']:6d} "
                f"{r['sensitive_kg']:7.0f}  {'★' if r['frontier'] else '—'}", fontsize=10.5, color=col, va="top")
    ax.text(2, 4, "Frontier = Pareto(risk,NOK,salt) & missed=0 → none qualify: every policy misses jobs. Honest empty frontier.",
            fontsize=8.5, color=AM, va="bottom")
    # Pareto scatter
    ax2 = fig.add_axes([0.66, 0.685, 0.30, 0.19]); ax2.set_facecolor(PANEL)
    for r in runs:
        ax2.scatter(r["nok"]/1000, r["risk"], s=r["salt_kg"]/12, c=CY, alpha=.75, edgecolors=TX, lw=.5)
        ax2.annotate(r["policy"][:4], (r["nok"]/1000, r["risk"]), fontsize=7.5, color=MUT,
                     xytext=(3, 3), textcoords="offset points")
    ax2.set_xlabel("cost kNOK (scenario)"); ax2.set_ylabel("risk (proxy)")
    ax2.set_title("Pareto scatter · bubble = salt kg", color=CY, fontsize=10, loc="left")
    ax2.tick_params(labelsize=8); ax2.grid(color=LINE, lw=.4)
    # 06 SURFACE
    ax = panel(fig, 0.03, 0.415, 0.60, 0.225, "06  SURFACE — edge×hour physics proxy  [UNCALIBRATED]")
    res = [r for r in runs if r["policy"] == "residual"][0]
    rows = [r for r in res["rows"] if r["edge"] == 17] or res["rows"][:24]  # bridge edge
    hrs = [r["hour"] for r in rows]
    for key, col, lab_ in [("friction", GR, "friction μ"), ("ice_pct", RD, "ice %"),
                           ("refreeze_proxy_pct", AM, "refreeze %")]:
        ax.plot([4 + h*3.8 for h in hrs], [12 + r[key]*(70 if key=="friction" else 0.7) for r in rows],
                color=col, lw=2, label=lab_)
    ax.legend(loc="upper right", fontsize=9, facecolor=PANEL, edgecolor=LINE, labelcolor=TX)
    ax.text(2, 88, "bridge edge 17 · residual policy · 24 h synthetic weather (+3→−3→+3 °C)", fontsize=10, color=MUT, va="top")
    ax.text(2, 4, "bridge −1°C · tunnel +1°C · plough snow×0.2 · runoff>0.7mm wash-off · traffic decay exp(−0.0004·veh) · σ=1 band ±1.96σ",
            fontsize=8.5, color=MUT, va="bottom")
    ax3 = fig.add_axes([0.66, 0.445, 0.30, 0.165]); ax3.set_facecolor(PANEL)
    salt = [r["salt_g_m2"] for r in rows]; air = [r["air_c"] for r in rows]
    ax3.plot(hrs, salt, color=CY, lw=2, label="salt g/m²"); ax3.plot(hrs, air, color=AM, lw=2, label="air °C")
    ax3.axhline(0, color=RD, lw=.8); ax3.legend(fontsize=8, facecolor=PANEL, edgecolor=LINE, labelcolor=TX)
    ax3.set_title("residual salt vs air temp", color=CY, fontsize=10, loc="left")
    ax3.tick_params(labelsize=8); ax3.grid(color=LINE, lw=.4)
    # 07 FLEET
    ax = panel(fig, 0.03, 0.205, 0.60, 0.195, "07  FLEET + ROUTE AUDIT  [SCENARIO]")
    from collections import Counter
    jc = Counter(j["truck"] for j in res["jobs"])
    ax.text(2, 88, f"trucks {cfg['trucks']} · shift {cfg['shift_h']}h · hopper {cfg['hopper_kg']}kg · brine {cfg['brine_l']}L · "
            f"reload {cfg['reload_min']}min · service {cfg['service_kmh']} / travel {cfg['travel_kmh']} km/h", fontsize=10, color=MUT, va="top")
    for t in range(cfg["trucks"]):
        ax.text(2, 76 - t*11, f"truck {t}: {jc.get(t,0):3d} jobs" + ("  ← FAILS hour 6 (scenario)" if t == 0 else ""),
                fontsize=11, color=RD if t == 0 else TX, va="top")
    fd = res["failure_delta"]
    ax.text(2, 26, f"failure delta (residual): risk {fd['risk']:+.0f} · missed {fd['missed']:+d} · salt {fd['salt_kg']:+.0f}kg · NOK {fd['nok']:+.0f}",
            fontsize=10.5, color=AM, va="top")
    ax.text(2, 14, f"violations {len(res['violations'])} — first: {res['violations'][0][2] if res['violations'] else 'none'}",
            fontsize=9, color=MUT, va="top")
    ax.text(2, 4, "directed legal depot loops · forbidden turns honoured · greedy earliest-finish · gap=null (no optimality claim)",
            fontsize=8.5, color=MUT, va="bottom")
    # 08 MASS / BASELINE / EVIDENCE
    ax = panel(fig, 0.66, 0.205, 0.31, 0.195, "08  MASS · BASELINE · EVIDENCE")
    labels = ["initial", "applied", "loss", "remaining"]
    vals = [mass["salt_initial_kg"], mass["salt_applied_kg"], mass["salt_loss_kg"], mass["salt_remaining_kg"]]
    for i, (l, v) in enumerate(zip(labels, vals)):
        y = 82 - i * 13
        ax.add_patch(plt.Rectangle((30, y-4), 62*v/max(vals), 7, fc=CY if i != 2 else RD, alpha=.85))
        ax.text(2, y, l, fontsize=10, va="center"); ax.text(94, y, f"{v:.0f}kg", fontsize=9, va="center", ha="right")
    ax.text(2, 30, "baseline cells class×AADT median NOK/lane-km [SYNTHETIC ledger n=600]", fontsize=8.5, color=MUT, va="top")
    piv = cells.pivot(index="road_class", columns="aadt_band", values="weighted_cost_per_lane_km")
    ax.text(2, 24, "     <2k  2-8k 8-20k  ≥20k\n" + "\n".join(
        f"  {r}  " + " ".join(f"{piv.loc[r,c]:4.0f}" for c in ["<2k","2-8k","8-20k",">=20k"]) for r in "ABC"),
        fontsize=9.5, va="top")
    ax.text(2, 3, "1% of 1.4bn = 14 MNOK arithmetic only\nsaving = null until paired friction evidence ≥20 blocks",
            fontsize=8, color=AM, va="bottom")
    fig.text(0.03, 0.175, "MISSING (labelled, not invented): DATEX road-surface temp/friction · Frost/ERA5 · R610 floors · residual measured · ELRAPP · real fleet", fontsize=9.5, color=RD)
    fig.text(0.03, 0.15, "Place layer REAL (OSM ODbL · NVDB NLOD · MET CC BY 4.0). Machinery SCENARIO: schematic network + "
             "synthetic weather/ledger, uncalibrated proxies. No operational clearance.", fontsize=9.5, color=MUT)
    fig.text(0.03, 0.125, f"Evidence: {lab['evidence']} · audit violations {lab['audit']['violations']} · solver {lab['audit']['solver_status']} · "
             "baseline abstain: hypothetical arithmetic only", fontsize=9, color=MUT)
    # mini map strip: reuse existing telemetry plate as thumbnail
    try:
        from PIL import Image
        im = Image.open(f"{F}/{slug}-telemetry-gis-plate-2026-12-27.png")
        axm = fig.add_axes([0.03, 0.015, 0.94, 0.095]); axm.imshow(im); axm.axis("off")
        axm.set_title("identity-lock v1 telemetry plate (panels 01–04) — same place, same fetch", color=MUT, fontsize=9, loc="left")
    except Exception as e:
        fig.text(0.03, 0.05, f"v1 plate thumbnail unavailable: {e}", color=RD)
    out = f"{F}/{slug}-telemetry-v2-panels05-08-2026-12-27.png"
    fig.savefig(out, facecolor=BG, dpi=110); plt.close(fig)
    return out

outs = [plate("averoy-telemetry-gis-2026-12-27.json", "averoy"),
        plate("oslo-telemetry-gis-2026-12-27.json", "oslo"),
        plate("bodo-telemetry-gis-2026-12-27.json", "bodo")]

# Abhinav second poster — Averøy policy/frontier
fig = plt.figure(figsize=(12, 15), facecolor="#1C1A19")
fig.text(0.07, 0.965, "which policy, at what risk?", fontsize=15, style="italic", color="#C9BBA3")
fig.text(0.07, 0.90, "AVERØY", fontsize=54, weight="bold", color="#E8DFD0")
fig.text(0.07, 0.875, "salting policy lab · scenario, not dispatch", fontsize=13, color="#C9BBA3")
ax = fig.add_axes([0.07, 0.38, 0.86, 0.44]); ax.set_facecolor("#1C1A19")
for r in runs:
    ax.scatter(r["nok"]/1000, r["risk"], s=r["salt_kg"]/8, c="#C96F4A", alpha=.8, edgecolors="#E8DFD0", lw=.7)
    ax.annotate(r["policy"], (r["nok"]/1000, r["risk"]), fontsize=11, color="#E8DFD0",
                xytext=(6, 6), textcoords="offset points")
ax.set_xlabel("cost · thousand NOK (scenario)", color="#C9BBA3")
ax.set_ylabel("risk proxy", color="#C9BBA3")
ax.tick_params(colors="#C9BBA3"); ax.grid(color="#3a3532", lw=.5)
for s in ax.spines.values(): s.set_color("#3a3532")
fig.text(0.07, 0.31, "Eight dose policies. Bubble = salt. No policy reaches\nmissed = 0, so the Pareto frontier is honestly empty.\n"
         "Gated winter run REFUSED (G2/G6) — KPIs withheld.", fontsize=14, color="#E8DFD0", va="top")
fig.text(0.07, 0.17, f"RUN {RUN_ID} · winter_lab @ b51f50b · schematic network,\nsynthetic weather · saving = null · readiness not dispatch",
         fontsize=10, color="#8a7f6d", va="top")
for i, hx in enumerate(["#1C1A19", "#E8DFD0", "#C96F4A", "#C9BBA3"]):
    fig.patches.append(plt.Rectangle((0.07+i*0.09, 0.06), 0.07, 0.025, fc=hx, ec="#3a3532", transform=fig.transFigure))
    fig.text(0.07+i*0.09, 0.045, hx, fontsize=8, color="#8a7f6d")
out = f"{F}/averoy-abhinav-policy-poster-2026-12-27.png"
fig.savefig(out, facecolor="#1C1A19", dpi=110); plt.close(fig); outs.append(out)

summary = {"run_id": RUN_ID, "refused": ["G2_feasibility", "G6_straddle"],
           "policies": [{k: r[k] for k in ("policy","salt_kg","risk","nok","missed","frontier")} for r in runs],
           "mass_kg": mass, "saving_nok": None, "evidence": lab["evidence"], "files": outs}
json.dump(summary, open(f"{F}/v2-panels05-08-summary-2026-12-27.json", "w"), indent=1, default=str)
print("\n".join(outs))
