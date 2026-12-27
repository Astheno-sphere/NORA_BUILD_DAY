# TELEMETRY GIS — IDENTITY LOCK (base visual / dashboard)

Locked: 2026-12-27, at Arshad's direction: "identity lock these visuals and
dashboard as a base." Source of truth = Averøy telemetry plate + HTML.
Every new place (Oslo, Molde, …) is built on this base. Surgical tweaks
only; no redesign, no light theme, no decorative numbers. Arshad's pixel
verdict outranks whipster PASS and green checks.

## Canonical files (the locked base)

- Plate: `averoy-telemetry-gis-plate-2026-12-27.png` (3200×2000, fig 16×10 in @200 dpi)
- Interactive: `averoy-telemetry-gis-2026-12-27.html` (offline canvas, hover roads)
- Data: `averoy-telemetry-gis-2026-12-27.geojson` (building/water/landuse/road_edge,
  `height_m` + `height_source`), `averoy-telemetry-gis-2026-12-27.json`
  (conditions, triggers, params, stats, top_edges, provenance)
- Generator: `averoy_telemetry_2026-12-27.py` (venv-geo python)
- Per-edge join it consumes: `averoy_scientific_gis_2026-12-27.py` →
  `averoy-scientific-gis-2026-12-27.{json,geojson}`

## Layout (exact, figure fractions)

- Header bar: `[0.008, 0.945, 0.984, 0.048]`, fill `#16202a`, edge `#263442`.
  Left: `<PLACE>  TELEMETRY GIS  ·  OSM BUILDINGS+HEIGHTS · WATER/LANDUSE/ROADS/LABELS · SALTING READINESS`
  13pt bold mono, `#d9e6f0`. Right: verdict, 12pt bold mono, green `#4ade80`
  if NO trigger, amber `#ffb454` otherwise, right-aligned.
- Map: `[0.008, 0.075, 0.575, 0.862]`, sea face `#0a3049`, aspect
  `1/cos(lat)`, tick labels 7pt `#8fa5b5`, spines `#263442`.
  - Land/sea: coastline flood-fill mask (900×800 grid, coastline = barrier,
    sea seeded from borders), land `#2a4436` alpha .95 z0. Never invent land.
  - Landuse polygons z1 alpha .9: farmland `#23301f`, grass `#1d2f24`,
    forest/wood `#17301f`, residential `#1b2430`, industrial `#26222c`,
    wetland `#17333a`, heath `#2a2f1e`, scrub `#1e2f22`, pitch/park `#1d3a2a`,
    default `#1a2733`. Water z2 fill `#16405c` edge `#2b6a94` lw .4.
    Coastline z3 `#3d7ea6` lw .7.
  - Buildings z4: footprint fill `#33465c` edge `#5a748f` lw .25 alpha .95.
    Height extrusion z5 ONLY where height known: offset
    `dx=h·0.000012, dy=h·0.000018` deg, amber `#ffb454` = OSM `height` tag,
    cyan `#38d6e8` = `building:levels`×3.0 m estimate, edge `#0a0e12` lw .2
    alpha .75. Unknown height = footprint only, never invented.
  - Roads by class: service `#3a4a5a` .35 z6; residential/unclassified
    `#54687c` .6 z7; tertiary `#7d97ad` .9 z8; secondary `#a8c4da` 1.2 z9.
    Primary/trunk score-coloured lw 2.0 z10 round caps: red `#f87171`
    score ≥70, amber `#ffb454` ≥40, else `#e8f2fa`.
  - Top-5 edges: amber disc ms13, black bold number, z12/13.
  - Place labels z14: `#e8f2fa`, town/village 8pt bold, else 6.5pt,
    dark bbox `#0a0e12` alpha .65 pad .18, greedy de-collide
    (Δlon<0.035 & Δlat<0.012 in Averøy; scale per place, keep rule).
  - North arrow top-right + "N" 10pt bold; scale bar bottom-left
    (2 km Averøy; choose 1/2/5 km to fit, label it), lw3 `#d9e6f0`.
  - Map caption top-left, 7.5pt mono `#8fa5b5` on `#0a0e12` bbox alpha .85:
    buildings in view, extruded h-known + colour meaning, road edges,
    score thresholds, EPSG:4326.
- Inset (building-height zoom): `[0.015, 0.565, 0.20, 0.25]`, face
  `#14231f`, spine cyan `#38d6e8` lw1.4, no ticks. Tight named-centre bbox;
  buildings `#3d5875`/`#7d97ad`, extrusion offset ×5 map
  (`dx=h·0.00006, dy=h·0.00009`) alpha .85, roads `#9db8cc` .6 under.
  Label: `INSET <place> · buildings N · h-known N`, 7.5pt bold mono.
- Right column x=0.592 w=0.40, panels face `#10161d`, spine `#263442` lw1.2,
  title strip h=8% fill `#16202a`, title 10.5pt bold mono cyan `#38d6e8`
  at (2,96) in 0–100 panel coords. Body DejaVu Sans Mono.
  - `01 · TRUE CONDITIONS + TRIGGERS  (MET live)` `[0.592,0.705,0.40,0.232]`
    now-line + 24h-line, then 8 trigger rows `[tag] name value`,
    tag TRIGGER red / clear green / UNKNOWN amber, 8.0pt, dy 7.6 from y86.
  - `02 · TOP SALTING-READINESS EDGES  (per OSM edge)` `[0.592,0.475,0.40,0.222]`
    aligned columns `# ref/name score AADT acc win br km/h len h_m`,
    top-8, formula + NOT dispatch line last, 8.0pt dy 8.2.
  - `03 · GPT PARAMS / FETCHES  —  FACTORED vs MISSING` `[0.592,0.165,0.40,0.302]`
    18 rows `[STATUS] name detail`; FETCHED green, DERIVED cyan,
    PARTIAL amber, MISSING red; 7.6pt dy 4.85 from y87.
  - `04 · REFERENCES / APIS / LICENCES` `[0.592,0.075,0.40,0.082]`
    3 lines 7.8pt muted: licences, engine/ref, height rule.
- Footer: `[0.008, 0.008, 0.984, 0.058]`, face `#10161d` edge `#263442`.
  Line1 7.4pt mono muted: fetched UTC, OSM source, bbox, kommune,
  building height breakdown, layer counts. Line2 amber: INSTRUCTIONS
  (rerun script → plate+HTML+GeoJSON+JSON, hover HTML, QGIS style) +
  LIMITS (no DATEX/residual/R610/ELRAPP — readiness, NOT dispatch).
- Background `#0a0e12` everywhere. Palette: BG `#0a0e12`, PANEL `#10161d`,
  title strip `#16202a`, EDGE `#263442`, TXT `#d9e6f0`, MUT `#8fa5b5`,
  CY `#38d6e8`, AM `#ffb454`, GR `#4ade80`, RD `#f87171`. Mono only
  (DejaVu Sans Mono). No emoji, no light surfaces, no CDN in plate.

## Data rules (non-negotiable)

- Real fetched data only; every number traceable to source + fetched UTC
  on the plate. Missing = labelled MISSING/UNKNOWN, never filled.
- Buildings: height from OSM `height` tag, else `building:levels`×3.0 m
  labelled estimate, else footprint-only unknown. Counts of each on plate.
- Per-edge join: OSM highway ways (kept classes motorway…service/link)
  are the edges; NVDB 540 AADT / 570 accidents (+winter months 11,12,1,2,3)
  / 60 bridges / 581 tunnels / 105 speed sampled ≤250 m → nearest OSM
  vertex ≤350 m (EPSG:25833→4326 pyproj); match counts reported.
- Score (readiness order, NOT dispatch):
  `100·(0.35·AADT/max + 0.20·accidents/max + 0.15·class + 0.12·bridge/tunnel(cap3)/3
  + 0.10·speed/90 + 0.08·length(cap2km)/2000)`,
  class primary 1.0 secondary .85 tertiary .7 unclassified .5
  residential .4 service .25. Formula printed on plate.
- Conditions: MET locationforecast 2.0 compact, centre point, 24 h;
  dew point Magnus (a=17.27, b=237.7) labelled DERIVED.
- Triggers (8, fixed): air ≤+1 °C pre-salt, air ≤0 °C ice, dew spread
  ≤1 K frost, precip 24h >0 wash-off, RH ≥90% damp, wind ≥10 m/s
  blow-off, bridge decks in top routes, road-surface temp DATEX
  (UNKNOWN until wired). Verdict NO SALTING TRIGGER iff min24h >1 °C.
- GPT params panel (18 rows, fixed order): OSM graph, OSM buildings,
  OSM water/landuse, NVDB 540, 570, 60/581, 105, MET, dew DERIVED,
  Kartverket DTM1 PARTIAL (top-40 centroids), Trafikkdata PARTIAL
  (locations, no hourly volumes), DATEX MISSING, Frost/ERA5 MISSING,
  R610 MISSING, residual/brine MISSING, ELRAPP MISSING, fleet MISSING,
  graph routing PARTIAL. Update status only when actually wired+tested.
- Licences on plate: OSM Overpass ODbL · NVDB/Trafikkdata NLOD ·
  MET/Kartverket CC BY 4.0.

## HTML twin (same identity)

Dark `#0a0e12`, mono, grid 58%/42%, panels `#10161d`/`#263442`, cyan h2,
canvas map (land/water/buildings/extrusion/roads/places), hover road →
ref/name/class/score, tables TRIGGERS / TOP EDGES / GPT PARAMS /
REFERENCES with status colours. Offline, embedded data, no CDN.

## Whipster gate (FAIL if any)

Light surface · naked count without source/time · unlabelled synthetic
or estimate · invented height/terrain · straight invented sea leg ·
clipped/overlapping text · land invisible or sea/land swapped ·
verdict without trigger rows · MISSING hidden · table columns unaligned.
PASS is floor only; Arshad pixel verdict decides.

## Per-place deltas allowed

Place name, kommune, bbox/view, centre MET point, inset centre,
scale-bar length, label de-collide distances, road ref prefix in table
(E/F/Kv as fetched). Everything else identical.


## v2 (2026-12-27) — panels 05-08 + GIS tools
Panels 01-04 unchanged. Add 05 POLICY LAB, 06 SURFACE, 07 FLEET+ROUTE AUDIT, 08 MASS-BASELINE-EVIDENCE, header G0-G6/RUN_ID strip, QGIS/PostGIS/momepy panel. Exhaustive checklist: docs/EXHAUSTIVE-PARAMS-CHECKLIST.md. Abhinav: second policy/frontier poster, never cram. No lost features: buildings/heights, coastline, triggers, top edges, provenance remain.

## V3 (2026-12-27) — Alesund fineness lock + inner roads/lanes
Canonical fineness: Alesund fixed telemetry/Abhinav plates (score-coloured
roads, no cyan route swamp; coastline flood-fill land/sea; water/landuse/
coast/place labels; sentrum inset with building heights; aligned mono
panels 01-04; 20-row exhaustive params; no clipped tables). Any coarser
render = whipster FAIL.
Inner roads/lanes are first-class, not main-road residue:
- Fetch ALL highway classes incl. residential, living_street, service,
  unclassified, track, pedestrian, footway, path, cycleway, steps, corridor.
- lane_kind: main | inner_vehicle | inner_pedestrian on every edge/GeoJSON.
- inner_score (own scale, AADT does not crush lanes): 30% accidents
  (inner max) + 25% class + 20% length(cap 800m) + 15% bridge + 10%
  speed(cap 50) vehicle / named exposure pedestrian.
- Render order: pedestrian dotted violet, inner-vehicle by inner_score,
  main on top by locked score. Panel 02 tables top main + top inner-vehicle
  + top pedestrian lanes. by_highway_class counts/km in data JSON.
- Solver service set 45 main + 15 inner-vehicle; pedestrian lanes are
  streeing (gritting) candidates, NEVER in vehicle VRP, labelled as such.
