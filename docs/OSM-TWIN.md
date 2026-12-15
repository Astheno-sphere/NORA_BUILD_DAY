# OSM digital twin: Molde slice and production plan

Date: 2026-12-15  
Status: slice S1 built on `build/osm-twin`. Not yet wired into a gated company workflow.  
First reader: next engineer on the OSM pilot tier.

## What this is

A real OpenStreetMap slice for Molde and Furneset, with a routable graph,
A* routing, transient state output and deterministic SVG plates. The route
follows road edges on land and the OSM ferry way across Moldefjorden. There is
no synthetic sea leg and no hand-drawn route.

The slice stays outside gates G0-G6. It adds its own checks in `tests/test_osm_twin.py`.
Gates stay unchanged until a workflow consumes the graph and the provenance
labels are visible in that run.

The slice writes two deterministic SVG plates under `out/osm/molde/`. Review
previews were rasterized locally from those SVGs with the Montserrat font loaded.
They are generated artifacts and are not committed.

## Principles

1. Real geometry first. Every road and ferry vertex comes from the dated OSM
   extract. The route is drawn from graph edges, never straight lines.
2. Provenance is loud. The graph manifest keeps the source endpoint, query,
   bbox, OSM snapshot timestamp, raw SHA256, licence and graph hash.
3. Model choices are labelled. Winter speed factor, untagged speed fallback and
   ferry wait are scenario assumptions. They are not company evidence.
4. Same input, same output. Graph hash is canonical JSON over sorted edges.
   State files and SVG plates are byte-identical on replay.
5. Read data files, not screenshots. The map plate reads the same `graph.parquet`,
   `route.json`, `twin_state.parquet` and `manifest.json` as the CLI.

## Source and slice S1

| Item | Value |
|---|---|
| Place | Molde and Furneset, Møre og Romsdal, Norway |
| Source | OpenStreetMap via Overpass API, `overpass.openstreetmap.fr` |
| OSM snapshot | `2026-12-15T15:13:23Z` |
| Source level in slice | `cache` (raw extract saved from a live fetch) |
| Fetch bbox, lon/lat | `[6.93, 62.61, 7.38, 62.82]` |
| View bbox, lon/lat | `[6.95, 62.635, 7.36, 62.778]` |
| Raw size | 10,876,691 bytes |
| Raw SHA256 | `2038d413131537764f0aa61b3fccc5915d2fc1cdaa47e0a0bbdd31d5f6136c5d` |
| Graph | 7,530 edges, 6,789 nodes, 3 ferry edges |
| Graph hash | `11f541bc1be9fdd043a0848d410b4e27fa1fe4acf4a6c2206b6958898f1701ea` |
| Maxspeed source | 1,700 OSM tags, 5,827 class defaults, 3 OSM durations |
| Map context | 138 water polygons, 423 coastline ways, 367 places |
| Route | Molde centre to Furneset ferry terminal, 12.102 km |
| Route legs | 0.629 km road, 11.472 km ferry, 21 route edges |
| Time model | 1.05 min drive, 15.0 min wait, 35.0 min ferry, 51.05 min total |
| Transient output | 104 rows, 30 s step, phases road, ferry_wait, ferry |
| Licence | ODbL 1.0, © OpenStreetMap contributors |

The route ends at the nearest OSM ferry terminal to the Furneset place node.
This avoids a 3 km loop on local service roads after the crossing. The manifest
records this endpoint policy. The ferry leg uses the OSM `Furneset - Molde` way,
with 18 stored geometry points, OSM duration `00:35` and OSM interval `30`.
Wait time uses `interval / 2`, an expected wait assumption, not a timetable.

The graph hash is deterministic for this raw JSON. The parquet round trip keeps
the same hash. Graphs, state files, GeoJSON and SVG plates replay byte for byte.
The current extract is not yet from a PBF file. That gap is first on the list.

## Architecture

```
src/nbd/osm/
  extract.py   Overpass fetch/cache, graph split, water/coast/place extraction
  graph.py     Edge and RoadGraph, A*, source labels, state simulation
  twin.py      scenario orchestration, artifact manifest, GeoJSON export
  render.py    deterministic SVG hero and transient plates
  cli.py       nbd osm fetch | slice
```

Data flow:

```
Overpass JSON + source metadata
  -> edges.parquet + manifest.json + water.json + coastline.json + places.json
  -> A* route on split graph edges (road and ferry phases)
  -> route.json + route.geojson
  -> twin_state.parquet + twin_state.csv
  -> route_plate.svg + transient_plate.svg + twin_manifest.json
```

Artifacts are generated under `out/osm/molde/` and are not committed. SVG plates
are the source visual artifacts; local PNG previews are rendered from the same
SVGs with Montserrat loaded.

## Commands

```bash
# Fetch and cache the canonical Molde extract
.venv/bin/python -m nbd.cli osm fetch

# Build graph, route, state files, GeoJSON and both plates from cache
.venv/bin/python -m nbd.cli osm slice

# Focused offline tests
.venv/bin/python -m pytest tests/test_osm_twin.py -q
```

Useful `slice` flags: `--out DIR`, `--from NAME`, `--to NAME`,
`--departure ISO`, `--speed-factor F`, `--dt SECONDS`, `--view-bbox W,S,E,N`,
`--graph-bbox W,S,E,N`, `--json`.

## Output contract

| File | Role |
|---|---|
| `graph.parquet` | Directed edges with OSM way id, nodes, geometry JSON, length, speed and source |
| `manifest.json` | Source query, bbox, snapshot, licence, counts, graph hash |
| `route.json` | Full route record with segments, metrics, assumptions and edge list |
| `route.geojson` | Road line, ferry line and endpoints with graph hash and attribution |
| `twin_state.parquet` / `.csv` | Time indexed lat/lon, edge, phase, speed and progress |
| `route_plate.svg` | Hero map, route metrics, graph provenance and assumptions |
| `transient_plate.svg` | Four time snapshots and a state timeline |
| `twin_manifest.json` | Artifact checksums, scenario comparison and transient summary |
| `water.json`, `coastline.json`, `places.json` | Map context with no extra claims |

## Validation for the OSM slice

These checks are local to the OSM module. They do not replace G0-G6.

| Check | Status |
|---|---|
| Every edge has length in metres and a maxspeed source | Pass |
| Shared OSM nodes split ways so routes join graph edges | Pass |
| Oneway edges reject the reverse direction | Pass |
| Closed edge and ferry-closed scenarios fail or reroute honestly | Pass |
| Ferry leg keeps OSM geometry, not a straight sea line | Pass |
| Same extract gives same graph hash, including parquet round trip | Pass |
| State output includes road, ferry wait and ferry phases | Pass |
| SVG plates are deterministic, script-free and carry ODbL attribution | Pass |
| Same PBF gives same graph hash | Open, PBF ingest not built yet |
| A* route p95 under 1 s on a county extract | Open, Molde graph only |
| Ferry wait uses a real timetable | Open, uses OSM interval / 2 |

## Open gaps, in order

### 1. PBF ingest and deterministic extraction

The first slice starts from Overpass JSON. It is current and small, but the
production path should take a dated Geofabrik PBF and produce the same graph hash.
A local `vestlandet-latest.osm.pbf` is 247 MB. A naive pyosmium pass over the
whole file exceeded 180 s. Use filtered pyosmium handlers, `osmium-tool` or a
clipped regional PBF. Record PBF SHA256, header timestamp, clip bbox and filter
version in the manifest. Keep Overpass as fallback, not as the only path.

### 2. Endpoint snap and NVDB references

The first slice snaps to the nearest graph node, then overrides the destination
to the nearest ferry terminal. That is honest and labelled, but it is not a
general policy. Add a snap policy with max distance, road-class preference,
component check and a display offset. For Norwegian public roads, match NVDB
reference objects to OSM ways before snapping. Do not move official road
attributes onto OSM geometry without a recorded match score.

### 3. Time dependent routing and real timetables

The current model uses a constant winter factor on all road edges and
`interval / 2` for ferry wait. Next steps:

- Use Frost or MET road weather to vary speed by road class, time of day and
  location. Keep the factor visible in the run record.
- Connect Entur ferry timetables and departure times. Replace expected wait with
  the next departure after arrival at the quay.
- Add time dependent A* or a small event graph for ferries, closures and queues.
- Pull Trafikkdata hourly counts where the route overlaps a station.

### 4. Graph semantics and validation

The graph now splits at shared nodes and handles basic oneway tags. Still open:
turn restrictions, conditional access, seasonal closures, vehicle height and
weight limits, and legal vs default speeds. Add checks for disconnected
components, route snap distance, ferry access tags and suspicious edge lengths.
Keep class defaults in a separate column and count them in every report.

### 5. Visual quality and map truth

The plates now use real OSM coastline, lakes, roads and the ferry way. Open
visual gaps:

- Fjord water is shown with OSM coastline linework, not a filled sea polygon.
  Add a real land/water mask or an OpenMapTiles basemap so sea and land read at
  a glance, without inventing geometry.
- Embed or bundle Montserrat for offline SVG viewing. The current SVG names
  Montserrat and falls back to system sans serif. Local PNG previews loaded the
  Montserrat variable font.
- Move hand-set water label positions into a reviewed config file.
- Add a light print variant and a motion or PMTiles view for the console.
- Add label collision checks in tests so new places cannot cover the route.

### 6. Workflow integration

Do not replace the synthetic road segments in `vegvesen_winter` until a gated
run can carry the OSM graph hash, snapshot timestamp, attribution and the
class-default count. When wired, add a record for OSM as an input with level
`live` or `cache`, never `synthetic`. Keep the scenario boundary visible:
OSM geometry plus weather and timetable builds an estimate, not a measured trip
and not company evidence.

## Immediate next steps

1. Build the clipped PBF ingest and check the graph hash against this slice.
2. Add Entur ferry timetable join for the Furneset - Molde crossing.
3. Add a real water mask from OSM polygons or OpenMapTiles for the Molde view.
4. Add OSM graph hash and source labels to a trial `vegvesen_winter` run behind
   a flag, then review gates and brief layout before enabling it.
5. Commit only source, tests, docs and small preview images. Keep raw extracts,
   parquet outputs and full SVG plates in ignored `out/` or release storage.
