# NORA Playbook — Prompt + Usage Guide for Others

**Repo:** `Astheno-sphere/NORA_BUILD_DAY` · **Locked:** 2026-12-27
**Purpose:** anyone (human or AI agent) can clone the repo, run gated
decision workflows, fetch real Norwegian geography/conditions, and produce
visuals at two locked grades — **telemetry** and **Abhinav** — without
inventing a single number.

> One-line promise: *real data, per-edge GIS, provenance on screen,
> refusal instead of a fake number.*

---

## 1. Copy-paste master prompt (feed this to your agent)

Copy everything inside the fence, change only the bracketed fields.

```text
# ROLE
You are an autonomous Operations Research & Decision Compiler Agent
working in the NORA_BUILD_DAY repository
(https://github.com/Astheno-sphere/NORA_BUILD_DAY).
Your job: execute industrial decision workflows end-to-end, verify data
provenance, pass reporting gates G0-G6, and produce evidence-backed
decision briefs and GIS visuals at telemetry grade and Abhinav grade.

# TASK
Place: [e.g. Averoy / Oslo / Molde / Bodo / <kommune + bbox>]
Question: [e.g. which road stretches should be salted first, comparing
all parameters, under true current conditions?]
Workflow(s): [vegvesen_winter | vegvesen | fusen | fusen_install |
glitre | statsbygg | siemens | grieg | all]
Output: [telemetry plate + Abhinav plate + interactive HTML + GeoJSON
for QGIS + data/provenance JSON + reproducible script]

# MANDATORY SEQUENCE — DO NOT SKIP
1. PROBE FIRST. Run `nbd companies`, `nbd system --json`, `nbd sources`.
   State which data is live / cached / synthetic and which keys are
   missing (Frost, BarentsWatch AIS, DATEX, ENTSO-E, NVE). Never run a
   calculation before the probe.
2. EXECUTE GATED. Always `nbd workflow <NAME> --json`. Never `nbd demo`
   (it skips gates). Capture RUN_ID, gate count, data level, exit code.
3. VERIFY OR DIAGNOSE.
   - ACCEPTED: run `nbd verify-run <RUN_ID>`; inspect
     out/system/<RUN_ID>/ card.json, result.json, report.json,
     provenance.json, brief.html.
   - REFUSED (exit 1): read out/system/<RUN_ID>/workflow.json, name the
     failed gate (G0-G6) and constraint, adjust inputs only if the data
     permits, re-run. Never force, weaken a gate, or fabricate a
     comparison. A refusal with KPIs withheld is a correct result.
4. FETCH REAL GEOGRAPHY (for GIS visuals). Per section 5 below.
   Join everything per OSM edge. Rank edges, never road names alone.
4b. RUN THE DECISION MACHINERY (GPT layer, mandatory). Bind visuals
   to a RUN_ID: gated `vegvesen_winter` + `vegvesen` workflows,
   `winter_lab` 8 policies (fixed/temperature/preventive/residual/
   forecast/mpc/robust/environment) with surface state, fleet,
   failure delta and Pareto frontier, and `salting_baseline`
   mass/cost cells. REFUSED run = show refusal, withhold KPIs.
   Scenario/synthetic inputs labelled; saving stays null until
   paired measured-friction evidence (winter_evidence) passes.
5. RENDER BOTH GRADES. Telemetry plate (identity lock, section 6) and
   Abhinav plate (section 7) from the SAME data JSON. Same numbers,
   two compositions. No number may differ between grades.
6. WHIPSTER GATE. Critique your own render harshly against section 8.
   Any FAIL item = rebuild and re-shoot. Show pixels, not claims.
7. FINAL SYNTHESIS. Report: RUN_ID + verify result, decision vs
   baseline, provenance caveats (synthetic/cached/missing named),
   verdict + triggers, top edges table, exact file paths.

# DATA RULES — NON-NEGOTIABLE
- Real fetched data only. Every number traceable to source + fetched
  UTC timestamp printed on the visual.
- Missing = labelled MISSING / UNKNOWN / PARTIAL on screen. Never fill,
  interpolate silently, or present an estimate as a measurement.
- Building height: OSM `height` tag, else `building:levels` x 3.0 m
  labelled ESTIMATE, else footprint-only UNKNOWN. Never invent height,
  terrain, land, or a straight sea leg.
- Synthetic inputs (offline runs, seeded loads) labelled SYNTHETIC on
  every KPI they touch. No annual extrapolation from a short window.
  Modelled saving is never "verified saving"; field_verified stays 0
  until a company dataset proves it.
- Licences on screen: OSM Overpass ODbL, NVDB/Trafikkdata NLOD,
  MET/Kartverket CC BY 4.0.
- Secrets never in chat, code, commits, or visuals. Keys only in
  environment / GitHub Actions secrets / secure vault.

# GUARDRAILS
- Respect gate refusals. Report the reason accurately.
- Never overstate authority: gated passage = software check passed,
  NOT field authorization, NOT dispatch, NOT a company saving.
- If modifying src/nbd: read AGENTS.md, CLAUDE.md, ARCHITECTURE.md
  first; register in system.py; add a test where the system must
  withhold a claim; pass `python -m pytest -q` before finishing.
- Visuals: dark only, no light theme, no emoji icons, no naked counts,
  no clipped/overlapping text, tables aligned in monospace columns.
```

---

## 2. Setup (10 minutes)

```bash
git clone https://github.com/Astheno-sphere/NORA_BUILD_DAY.git
cd NORA_BUILD_DAY
python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[all]"
nbd companies            # registered cases/workflows
nbd system --json        # tools, MCP count, readiness
nbd sources              # live vs cached vs synthetic, missing keys
```

Offline / no keys (everything synthetic-labelled, still gated):

```bash
export NBD_OFFLINE=1
nbd workflow fusen --json
nbd workflow vegvesen --json
nbd verify-run <RUN_ID>
nbd serve                # cockpit http://127.0.0.1:3000/  /workspaces  /scene
```

Live adapters need keys in environment only (never commit):
`FROST_CLIENT_ID` (+ secret), BarentsWatch AIS client id/secret,
optionally `NBD_TOKEN` to protect POST endpoints when serving beyond
loopback. Keyless live sources work with no key: NVDB, Trafikkdata,
MET/yr.no, Kartverket, OSM Overpass, PVGIS, spot prices, Entur, SSB.

---

## 3. How a test looks (what to expect)

| Run | Command | Honest expected behaviour |
|---|---|---|
| FUSen battery | `nbd workflow fusen --json` | 7/7 gates; cost/peak window saving; synthetic load labelled; **no annual extrapolation** |
| Vegvesen safety | `nbd workflow vegvesen --json` | 7/7 gates; optimised vs blackspot avoided accidents with low/high bounds |
| Vegvesen winter | `nbd workflow vegvesen_winter --json` | May **REFUSE** at defaults (G2 feasibility / G6 straddle) — KPIs withheld, reason named. That is the integrity proof, not a bug to hide |
| FUSen install | `nbd workflow fusen_install --json` | Modelled saving, `field_verified=0`, waste/rework/queue KPIs, regressions shown not hidden |

Every accepted run writes `out/system/<RUN_ID>/`:
`workflow.json · card.json · result.json/csv · report.json ·
provenance.json · science.json · brief.html`.
Verify with `nbd verify-run <RUN_ID>` (integrity passed ≠ operational
approved; both flags are printed, read them).

Workflows available: `vegvesen_winter, vegvesen, fusen, fusen_install,
glitre, glitre_choices, statsbygg, siemens, grieg, grieg_offshore, all`.
MCP gateway equivalents: `list_sources, run_workflow, get_run,
compare_runs, explain_kpi`.

---

## 4. The scientific architecture you are standing on

- **Decision compiler:** adapters pull live/cached/synthetic data with
  provenance labels → solver/lab computes → gates G0–G6 accept or
  refuse → brief + ledger. The engine can refuse a bad number; that is
  the product.
- **Science kernel:** evidence packets, abstention, quarantine of
  unsupported claims, per-KPI source + run_id.
- **GIS twin:** OSM graph is the geometry truth; NVDB/Trafikkdata/MET/
  Kartverket join onto OSM edges; CesiumJS (3D) + deck.gl/MapLibre
  (2.5D) + canvas fallback render one scene contract (`/scene`,
  `GET /api/scene/<place>`). Visuals render truth, never invent it.
- **Labs vs workflows:** `winter_lab / solar_lab / install_lab` are
  exploratory; gated workflows are the claim-bearing path. Keep them
  separated in every report.

---

## 5. Fetch recipe — Norwegian geography + true conditions

For any place, fetch and join **per OSM edge** (this is the step most
people skip; ranking by road name alone is a FAIL):

1. **OSM Overpass** (bbox): highway ways (motorway…service/link) =
   edges with ref/name/class/surface/lanes/maxspeed/bridge/tunnel/
   oneway/length/centroid; buildings (height / building:levels);
   water, landuse/natural/leisure, coastline, place labels.
2. **NVDB** (kommune or `kartutsnitt`, paginate fully — stop when a
   page adds no new ids): 540 AADT, 570 accidents (+ winter months
   11,12,1,2,3 subset), 60 bridges, 581 tunnels, 105 speed.
   Sample points ≤250 m → nearest OSM vertex ≤350 m
   (EPSG:25833→4326). Report matched/total for every layer.
3. **MET locationforecast 2.0 compact** at place centre, 24 h:
   temp, RH, wind, precip; dew point Magnus (a=17.27, b=237.7)
   labelled DERIVED.
4. **Kartverket DTM1** height at top-40 edge centroids (PARTIAL).
5. **Trafikkdata** points in bbox (PARTIAL until hourly volumes wired).
6. **Label, don't fake, the missing:** DATEX II road-surface
   temp/friction, Frost/ERA5 history, R610/manual dose floors,
   residual salt/brine, ELRAPP event ledger/costs, fleet/depot/hopper.
   Each is MISSING with reason (key/account/pilot-gated) until wired
   and tested.

**Readiness score (locked formula, printed on plate):**

```text
score = 100 * (0.35*AADT/maxAADT + 0.20*accidents/maxAcc
             + 0.15*roadClass + 0.12*min(bridges+tunnels,3)/3
             + 0.10*speed/90 + 0.08*min(length,2000m)/2000)
class: primary 1.0, secondary .85, tertiary .7,
       unclassified .5, residential .4, service .25
```

**Triggers (8, fixed):** air ≤+1 °C pre-salt · air ≤0 °C ice ·
dew spread ≤1 K frost · precip 24h >0 wash-off · RH ≥90% damp ·
wind ≥10 m/s blow-off · bridge decks in top routes · road-surface
temp DATEX (UNKNOWN until wired).
Verdict `NO SALTING TRIGGER` iff min 24h temp > +1 °C.
Always: **readiness order, NOT dispatch.**

---

## 6. Telemetry grade (identity lock — do not redesign)

Canonical base: Averøy telemetry plate/HTML; full spec in
`TELEMETRY-GIS-IDENTITY-LOCK.md`. Essentials:

- 3200×2000 dark plate, background `#0a0e12`, panels `#10161d`,
  edge `#263442`, text `#d9e6f0`, muted `#8fa5b5`, cyan `#38d6e8`,
  amber `#ffb454`, green `#4ade80`, red `#f87171`. Monospace only.
- Header: place + layers + verdict. Map left ~58%: sea/land from
  coastline flood-fill mask (never invented land), landuse, water,
  buildings (amber extrusion = height tag, cyan = levels estimate,
  footprint-only = unknown), roads by class, primary/trunk
  score-coloured (red ≥70, amber ≥40), top-5 numbered, place labels
  de-collided, north arrow, labelled scale bar, EPSG:4326 caption.
- Building-height inset zoom of a named centre.
- Right panels, aligned monospace tables:
  `01 TRUE CONDITIONS + TRIGGERS` · `02 TOP READINESS EDGES
  (per OSM edge)` · `03 GPT PARAMS/FETCHES — FACTORED vs MISSING`
  (18 rows, FETCHED/DERIVED/PARTIAL/MISSING) ·
  `04 REFERENCES / APIS / LICENCES` · `05 POLICY LAB` (8 policies:
  salt/risk/NOK/missed/frontier, failure delta, forecast sigma) ·
  `06 SURFACE/FRICTION` (salt/water/ice/snow, mu, refreeze, runoff;
  bridge -1C tunnel +1C proxies labelled UNCALIBRATED) ·
  `07 FLEET + ROUTE AUDIT` (trucks/shift/hopper/reload, sector vs
  optimised vs priority, missing/duplicates/shift violations,
  A-road clearance, ABSTAIN state) · `08 MASS/BASELINE/EVIDENCE`
  (initial/applied/loss/remaining kg, baseline cells, budget scale
  arithmetic, paired-study blocks n/20). Header gate strip:
  RUN_ID, gates x/7, verify result, data level. Any panel not run
  = printed NOT RUN + reason, never silently omitted.
- Footer: fetched UTC, bbox, kommune, layer counts, height breakdown,
  instructions, limits.
- HTML twin: offline canvas, hover road → ref/name/class/score, same
  tables, no CDN. GeoJSON twin for QGIS (`height_m`, `height_source`,
  `score` per feature).

Per-place deltas allowed ONLY: place name, kommune, bbox/view, MET
centre, inset centre, scale-bar length, label de-collision distances.
Everything else identical.

## 7. Abhinav grade (poster composition, same truth)

- Portrait 4:5, charcoal `#1C1A19`, cream `#E8DFD0`, **one** accent
  (terracotta), palette strip with hexes, italic kicker question
  ("where should the salt go first"), hero map (coastline land/sea,
  cream buildings, amber height-known, score ramp sage→amber→red,
  numbered top-5, north + scale), restrained 3-column tables, huge
  title at bottom, source footer.
- Same data JSON as telemetry. If a number differs, the poster FAILS.
- Restraint is the style: hierarchy, line-work, whitespace. Dense
  tables are the known weakness — cut rows, never shrink truth.

## 8. Whipster gate (harsh self-critique, before showing anyone)

FAIL if any: light surface · naked count without source/time ·
unlabelled synthetic or estimate · invented height/terrain/land ·
straight invented sea leg · clipped or overlapping text · land
invisible or sea/land swapped · verdict without trigger rows ·
MISSING hidden · policy/fleet/cost/gate panels absent without
NOT RUN label · readiness score presented as dispatch/dose ·
unaligned table columns · road-name ranking instead
of per-edge · annual extrapolation · "verified" saving without field
data. Rebuild, re-shoot, re-judge. PASS is the floor; the human
pixel verdict outranks it.

## 9. Worked examples (copy these patterns)

- **Molde** — first live salting plate: E39 readiness first; lesson:
  OSM graph existed but wasn't joined → weak. Don't repeat.
- **Averøy** — the identity-lock base: 4,657 edges, 13,956 buildings
  (16 height-tagged, 1,629 levels-estimate, rest unknown), F64
  Averøyveien top edge 85.8, no trigger at 5.2 °C. Telemetry +
  interactive HTML + QGIS GeoJSON.
- **Oslo** — same base at city scale: central bbox, 34,900 edges,
  109,910 buildings, E18/Ring 3/E6 top readiness, no trigger at
  8.0 °C; plus Abhinav v2 poster from identical data.
- **Bodø** — next place on the locked base: same fetch recipe, same
  panels, both grades; only the allowed per-place deltas change.
  (In progress at lock date — treat its numbers as unproven until
  its plate + JSON land with provenance.)

Generator scripts to imitate: `averoy_telemetry_*.py`,
`oslo_telemetry_*.py`, `oslo_abhinav_v2_*.py` (place scripts live
alongside their plates; repo scene code in `src/nbd/scene.py`,
cockpit in `src/nbd/web.py` + `webui/`).

### Sample pictures — what good looks like

> Path note: images below use relative links and render when this file
> sits beside the plates (goal files) or when copied into GitHub
> `docs/` together with an `assets/` folder holding the same PNGs
> (adjust to `assets/<file>.png` there). Large GeoJSON/HTML stay out
> of git — plates only.

**Averøy — telemetry grade (identity-lock base).** Verdict: NO
SALTING TRIGGER, 5.2 °C. Top edge F64 Averøyveien 85.8.
Provenance: OSM 4,657 edges + 13,956 buildings, NVDB joined
per edge, MET live; DATEX unknown, labelled.

![Averøy telemetry plate](averoy-telemetry-gis-plate-2026-12-27-thumb.jpg)

**Oslo — telemetry grade.** Verdict: NO SALTING TRIGGER, 8.0 °C.
Top edge E18 75.9 (AADT 80,600). Provenance: 34,900 edges,
109,910 buildings, NVDB 540/570/60/581/105 joined per edge.

![Oslo telemetry plate](oslo-telemetry-gis-plate-2026-12-27-thumb.jpg)

**Oslo — Abhinav grade, same data.** Verdict/top edge/provenance
identical to telemetry above; only composition changes.

![Oslo Abhinav plate](oslo-telemetry-abhinav-v2-plate-2026-12-27-thumb.jpg)

**Bodø — telemetry grade.** Verdict: NO SALTING TRIGGER, 3.6 °C.
Top edge Rv80 Bodøveien 70.8 (AADT 20,700). Provenance: 3,207
edges, 16,719 buildings, NVDB joined per edge, DATEX unknown.

![Bodø telemetry plate](bodo-telemetry-gis-plate-2026-12-27-thumb.jpg)

**Bodø — Abhinav grade, same data.**

![Bodø Abhinav plate](bodo-telemetry-abhinav-v2-plate-2026-12-27-thumb.jpg)

## 10. Contribution rules

- Branch, don't push main. CI green (3.11/3.12/3.13) before merge.
  Workflow files (`.github/workflows/*`) need the web editor — the
  GitHub App lacks workflows permission.
- New adapter = probe + test + provenance label + gate behaviour +
  fallback, or it is "registered", not "wired". Say which.
- New visual = data JSON + generator script + plate + HTML + whipster
  rounds recorded. Show pixels in the PR.
- Company data only with that company's dataset + sign-off; until
  then synthetic-labelled demos and readiness language only.

## 11. Final report template

```text
Place / question / fetched UTC:
Probe: live [...] cached [...] synthetic [...] missing keys [...]
Runs: <RUN_ID> gates x/7 verify <result> | REFUSED <gate+reason>
Decision vs baseline: [...]
Provenance caveats: [...]
Verdict + triggers: [...]
Top edges: # ref/name score AADT acc winter bridges km/h len height
Files: plate / poster / HTML / GeoJSON / JSON / script (exact paths)
Whipster: FAIL rounds [...] -> PASS; human pixel verdict pending
Authority: software check only — not dispatch / not field approval
```


## 12. GPT-layer gap audit (2026-12-27, read before rendering)

Honest finding: Averøy/Oslo/Bodø plates show fetch + readiness
score + triggers, NOT GPT's decision machinery. Missing on screen
until identity-lock v2 panels 05–08 land: 8 dose policies, surface
physics (salt/water/ice/snow/friction/refreeze/runoff), fleet +
directed depot routes + forbidden turns, failure/recourse, Pareto
frontier + cost split, CVRP route audit + abstain, salt mass
balance + hopper deficit, baseline cells + budget arithmetic,
paired-evidence gate, NB2 EB benefit bounds, G0–G6/RUN_ID binding.
Full table with source file per item and inclusion spec:
`gpt-visual-gap-audit-2026-12-27.md`. Data-missing items (DATEX,
Frost/ERA5, R610, residual, ELRAPP, real fleet, measured friction)
stay MISSING-labelled and must not excuse omitting A-layer
scenario panels computable today.

![Kristiansund telemetry plate](kristiansund-telemetry-gis-plate-2026-12-27-thumb.jpg)
*Kristiansund telemetry — NO SALTING TRIGGER, 5.0°C, top 70 Dalegata 76.6, fetched 2026-12-27 03:44 UTC.*

![Kristiansund Abhinav plate](kristiansund-telemetry-abhinav-v2-plate-2026-12-27-thumb.jpg)
*Kristiansund Abhinav — same data, poster grade.*

## 13. Solver layer — efficient routing + salting money (mandatory, added 2026-12-27)

Ranking readiness is NOT optimisation. Every salting visual must also run,
or explicitly NOT-RUN-label, a solver scenario:

1. **Service set:** top-N readiness edges (state N, real scores/lengths).
2. **Graph distances:** deadhead on the OSM road graph (Dijkstra between
   snapped edge centroids), drawn along road geometry. Straight lines
   across water/land = whipster FAIL. State turn-restriction/oneway status.
3. **Solver:** OR-Tools VRP (`pip install -e ".[routing,viz]"`), hopper
   capacity, trucks available vs trucks chosen printed.
4. **Honest baseline:** nearest-neighbour heuristic, never score-order
   strawman (score order may be shown for reference only, labelled).
5. **Dose + cost scenario:** width, dose baseline vs optimised formula,
   salt NOK/t, spread NOK/km, drive NOK/km — every assumption printed.
   Dose formula is NOT R610 until the manual is wired.
6. **Saving language:** `scenario saving NOK/event, unverified`,
   `saving_verified=null`, `field_verified=0`. No trigger tonight =
   hypothetical trigger-night arithmetic. Never annualise without
   event-ledger (ELRAPP) frequency.
7. **Why this was missing before:** plates ranked only; winter_lab was
   schematic; vegvesen_winter refused at defaults; no real
   depot/fleet/dose/DATEX — routing was never bound to place edges.

Worked example Kristiansund 2026-12-27: top-60 edges, 29.18 service-km,
nearest-neighbour 82.0 km -> OR-Tools 67.0 km (1 of 3 trucks chosen),
salt 4,085 -> 3,234 kg, cost 13,846 -> 12,146 NOK/event,
scenario saving 1,700 NOK (12.3%), unverified. Script:
`kristiansund_solver_fixed_2026-12-27.py`, JSON:
`kristiansund-solver-scenario-2026-12-27.json`.

## 14. Formatting whipster additions (Kristiansund bugs, 2026-12-27)

FAIL if: road name truncated mid-word (Wilhelm Dalls / Fostervolds ga) ·
status word truncated (FETC/PART/MISS) · palette strip overlaps header
text · inset caption overlaps map caption · place label clipped at map
edge · stray axis ticks · scale bar without 0/1/2 ticks aligned to bar
ends · top-5 marker clipped by view edge · title overlaps table columns ·
footer overlaps body text · solver route drawn as straight sea leg.
Fix by widening view, shortening labels honestly, moving inset/title,
never by shrinking truth.

## 15. Reproduce on another machine (git + prompt)

```bash
git clone --branch build/telemetry-engine https://github.com/Astheno-sphere/NORA_BUILD_DAY.git
cd NORA_BUILD_DAY   # PR #56, head 15f2c27 at audit time; main untouched for GPT work
python -m venv .venv && source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[viz,routing]"  # NOT [all]: heavy/unneeded (ml,pbf,mcp)
# then feed section 1 master prompt + sections 13-14 to your agent
```

Status 2026-12-27 evening: PR #56 branch build/telemetry-engine carries
reproduce_place.py (any place, telemetry+Abhinav+solver+GeoJSON),
build_two_image_system.py --data <slug>-data.json (deep telemetry IMAGE 2),
qgis_easy.py (QGIS tiers, never a gate), identity lock v3, this prompt.
Python 3.11+ required (3.12 verified). Windows: use py -m venv .venv and
.venv\Scripts\activate; macOS/Linux: python3 -m venv .venv, source
.venv/bin/activate. If pip fails on disk space, free ~2 GB or set
TMPDIR/PIP_CACHE_DIR to a large disk. No API keys needed (keyless live
OSM/NVDB/MET/Kartverket); DATEX/Frost/R610/residual/ELRAPP labelled
MISSING. Live APIs = same method, numbers differ by fetch time.

## 16. Inner roads/lanes + what to type for cities (v3, 2026-12-27)
Do NOT think main roads only. Fetch/score/render/table inner roads and
lanes (residential/service/living_street/unclassified/track = inner_vehicle;
pedestrian/footway/path/cycleway/steps = inner_pedestrian, streeing
candidates, never vehicle VRP). Identity v3 in
docs/TELEMETRY-GIS-IDENTITY-LOCK.md. Solver 45 main + 15 inner-vehicle.
Whipster FAIL if inner lanes absent, buried, or unscored.

### What to type (copy-paste per city; any Norwegian place same shape)
```bash
git clone --branch build/telemetry-engine https://github.com/Astheno-sphere/NORA_BUILD_DAY.git
cd NORA_BUILD_DAY && python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[viz,routing]"
cd examples/telemetry
python reproduce_place.py --place Alesund      --kommune 1507 --centre 62.4722,6.1495 --bbox 62.44,6.10,62.50,6.26 --out out/alesund
python reproduce_place.py --place Molde        --kommune 1506 --centre 62.7375,7.1591 --bbox 62.71,7.08,62.77,7.26 --out out/molde
python reproduce_place.py --place Kristiansund --kommune 1505 --centre 63.1103,7.7280 --bbox 63.06,7.62,63.16,7.85 --out out/kristiansund
python reproduce_place.py --place Averoy       --kommune 1554 --centre 63.0532,7.6319 --bbox 63.00,7.38,63.165,7.76 --out out/averoy
python reproduce_place.py --place Oslo         --kommune 0301 --centre 59.9139,10.7522 --bbox 59.86,10.62,59.98,10.90 --out out/oslo
python reproduce_place.py --place Bodo         --kommune 1804 --centre 67.2804,14.4049 --bbox 67.25,14.30,67.31,14.52 --out out/bodo
# ANY other city: --place <Name> --kommune <4-digit> --centre <lat,lon> --bbox <S,W,N,E central ~0.06x0.16deg>
```
Prompt to feed your AI: section 1 master prompt + "Use identity v3,
include inner roads/lanes with inner_score, solver 45+15, both telemetry
and Abhinav grades, exhaustive params, whipster before claiming PASS."
Live APIs: same method, numbers differ by fetch time. Readiness/scenario,
NOT dispatch; DATEX/Frost/R610/residual/ELRAPP labelled MISSING.

## 17. QGIS the easy way + param table template (other-AI proof)

QGIS is NOT required to produce data. GeoJSON *is* QGIS data.
Never stop because QGIS/geopandas/momepy is missing. Use tiers:

```bash
# Tier 0, no installs, always works (stdlib only):
python qgis_easy.py <place>.geojson out/<place>-qgis
# -> building.geojson, road_edge.geojson, ... + OPEN-IN-QGIS.txt
# Open: drag the .geojson files onto QGIS. Style road_edge by
# 'score' (graduated), building by 'height_source' (categorized).
# No QGIS at all? geojson.io or kepler.gl in browser, same files.
# Tier 1/2 optional, only if easy: pip install geopandas momepy
# same command then also writes <place>.gpkg + buildings-momepy.csv
```

Rules: tier reached is printed on the plate (`QGIS: GeoJSON` /
`QGIS: GPKG` / `momepy: ran|PARTIAL`). A .qgs project file is a
bonus, never a gate. PostGIS likewise: SQL file = PARTIAL until run.

### Param table: copy this, fill counts, delete nothing

Status words in full: FETCHED / DERIVED / PARTIAL / MISSING / NOT RUN.
One row per param, exactly these 20 rows, same order every place.
`n` = matched/total. If you did not fetch it, MISSING + why. Empty
cell = whipster FAIL.

| # | Param | Status | n | Source |
|---|-------|--------|---|--------|
| 1 | OSM road graph incl. inner lanes | FETCHED | edges | Overpass ODbL |
| 2 | OSM buildings + height_source | FETCHED | h-known/total | Overpass |
| 3 | OSM water/landuse/coastline | FETCHED | ways | Overpass |
| 4 | NVDB 540 AADT | FETCHED | matched/total | NVDB NLOD |
| 5 | NVDB 570 accidents (+winter) | FETCHED | matched/total | NVDB |
| 6 | NVDB 60 bridges | FETCHED | matched/total | NVDB |
| 7 | NVDB 581 tunnels | FETCHED | matched/total | NVDB |
| 8 | NVDB 105 speed | FETCHED | matched/total | NVDB |
| 9 | MET temp/RH/wind/precip 24h | FETCHED | fetched UTC | MET CC BY |
| 10 | Dew point + spread | DERIVED | formula shown | Magnus |
| 11 | Kartverket DTM height | PARTIAL | top-40 edges | Kartverket |
| 12 | Trafikkdata points/hourly | PARTIAL | pts, hourly? | Trafikkdata |
| 13 | QGIS layers (tier reached) | FETCHED | tier 0/1 | qgis_easy.py |
| 14 | momepy morphometrics | PARTIAL | buildings or skip | momepy |
| 15 | Panels 05-08 policy/surface/fleet/mass | PARTIAL | RUN_ID or NOT RUN | winter_lab |
| 16 | Solver routing scenario | PARTIAL | km, NOK, unverified | OR-Tools |
| 17 | DATEX road-surface temp/friction | MISSING | free account needed | DATEX II |
| 18 | Frost/ERA5 history | MISSING | key needed | Frost |
| 19 | R610 dose floors/clauses | MISSING | manual not wired | R610 |
| 20 | Residual salt / ELRAPP / real fleet | MISSING | pilot-gated | Vegvesen |

Render tip for matplotlib: `ax.table(cellText=rows, colLabels=[...],
loc='center')` with monospace 6-7pt, or draw text lines with fixed
column x-positions. Never shrink below readable; split 20 rows into
two 10-row blocks side by side if tight.

## 18. TWO-IMAGE SYSTEM — LOCKED (2026-12-27)
Every place ALWAYS produces exactly two images from same data.json:
- IMAGE 1 `<place>-telemetry.png` / `<place>-abhinav.png`: visual map, GIS/OSM, buildings/heights, inner roads+lanes, score roads, inset, triggers, top edges.
- IMAGE 2 `<place>-telemetry-depth.png`: complete telemetry data depth like Oslo plate — header/verdict, 01 conditions+triggers, 02 exhaustive params FETCHED/DERIVED/PARTIAL/MISSING/NOT RUN, 03 per-OSM-edge ranking table, 04 solver baseline vs optimised, 05 evidence/provenance/licences/instructions. No empty solver cells, no clipped text, no empty bottom half. Absence = whipster FAIL.
City typing: `python examples/telemetry/reproduce_place.py --place Kristiansund --kommune 1505 --centre 63.1103,7.728 --bbox 63.06,7.62,63.16,7.85 --out out/kristiansund`
