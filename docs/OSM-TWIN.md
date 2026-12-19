# OSM digital twin: Molde slice and production plan

Date: 2026-12-15  
Status: slice S2 built on `build/osm-twin`. PBF ingest, Entur timetable join, fjord mask and a trial `vegvesen_winter` flag are in place.

First reader: next engineer on the OSM pilot tier.

## What this is

A real OpenStreetMap slice for Molde and Furneset, with a routable graph,
A* routing, transient state output and deterministic SVG plates. The route
follows road edges on land and the OSM ferry way across Moldefjorden. There is
no synthetic sea leg and no hand-drawn route.

The slice adds its own checks in `tests/test_osm_twin.py`. The trial
`vegvesen_winter --osm` run keeps G0-G6 unchanged and records the OSM graph as a
`cache` input. The default workflow still uses its existing data path.

The slice writes two deterministic SVG plates under `out/osm/molde/`. PNG
previews are local QA files in the same folder. They are not committed and are
not part of the pull request. The SVG plates are also generated and ignored.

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

## Source and slice S2

| Item | Value |
|---|---|
| Place | Molde and Furneset, Møre og Romsdal, Norway |
| Source | OpenStreetMap via Overpass API, `overpass.openstreetmap.fr` |
| PBF path | `.cache/osm/vestlandet-latest.osm.pbf`, 247 MB |
| PBF SHA256 | `32a9147486ba647e2aa5a1363d031f874178143c16e37a9de221d6e31cea6b0c` |
| PBF header | `2026-12-14T21:21:21Z`, sequence 250 |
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
The wait is the next Entur departure after the quay arrival when Entur data is
available. If Entur is offline and no cache exists, the labelled `interval / 2`
assumption is used.

The graph hash is deterministic for this raw JSON. The parquet round trip keeps
the same hash. Graphs, state files, GeoJSON and SVG plates replay byte for byte.
A PBF built from the same Molde elements gives the same graph hash
`11f541bc…`. The full 247 MB Vestlandet PBF is supported, but a clipped regional
PBF is faster for routine runs.

## Architecture

```
src/nbd/osm/
  extract.py   Overpass fetch/cache, graph split, water/coast/place extraction
  pbf.py       pyosmium PBF ingest into the same element shape
  graph.py     Edge and RoadGraph, A*, source labels, state simulation
  timetable.py Entur departure cache and next-departure join
  water.py     fjord mask from OSM natural=bay centerlines
  twin.py      scenario orchestration, artifact manifest, GeoJSON export
  render.py    deterministic SVG hero and transient plates
  cli.py       nbd osm fetch | pbf | slice
```

Data flow:

```
Overpass JSON or PBF + source metadata
  -> edges.parquet + manifest.json + water.json + coastline.json + places.json
  -> A* route on split graph edges (road and ferry phases)
  -> Entur next departure after quay arrival, or labelled interval / 2
  -> route.json + route.geojson
  -> twin_state.parquet + twin_state.csv
  -> route_plate.svg + transient_plate.svg + twin_manifest.json
```

Artifacts are generated under `out/osm/molde/` and are not committed. SVG plates
are the source visual artifacts. PNG previews are local QA files, not committed
and not part of the pull request.

## Commands

```bash
# Fetch and cache the canonical Molde extract
.venv/bin/python -m nbd.cli osm fetch

# Ingest a PBF into the normal raw cache
.venv/bin/python -m nbd.cli osm pbf --pbf .cache/osm/vestlandet-latest.osm.pbf

# Build graph, route, state files, GeoJSON and both plates from cache
.venv/bin/python -m nbd.cli osm slice

# Read a PBF directly, or force the interval / 2 wait
.venv/bin/python -m nbd.cli osm slice --pbf .cache/osm/vestlandet-latest.osm.pbf
.venv/bin/python -m nbd.cli osm slice --no-timetable

# Trial workflow with the OSM graph
.venv/bin/python -m nbd.cli workflow vegvesen_winter --osm

# Focused offline tests
.venv/bin/python -m pytest tests/test_osm_twin.py -q
```

Useful `slice` flags: `--pbf PATH`, `--out DIR`, `--from NAME`, `--to NAME`,
`--departure ISO`, `--speed-factor F`, `--dt SECONDS`, `--view-bbox W,S,E,N`,
`--graph-bbox W,S,E,N`, `--no-timetable`, `--timetable-cache PATH`, `--json`.

## Output contract

| File | Role |
|---|---|
| `graph.parquet` | Directed edges with OSM way id, nodes, geometry JSON, length, speed and source |
| `manifest.json` | Source query or PBF hash, bbox, snapshot, licence, counts, graph hash, sea-mask stats |
| `route.json` | Full route record with segments, metrics, assumptions and edge list |
| `route.geojson` | Road line, ferry line and endpoints with graph hash and attribution |
| `twin_state.parquet` / `.csv` | Time indexed lat/lon, edge, phase, speed and progress |
| `route_plate.svg` | Hero map, route metrics, graph provenance and assumptions |
| `transient_plate.svg` | Four time snapshots and a state timeline |
| `twin_manifest.json` | Artifact checksums, scenario comparison and transient summary |
| `water.json`, `coastline.json`, `places.json` | Map context; `water.json` includes the buffered OSM bay mask |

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
| Same PBF gives same graph hash | Pass on a Molde PBF built from the cached elements (`11f541bc…`) |
| A* route p95 under 1 s on a county extract | Open, Molde graph only |
| Ferry wait uses a real timetable | Pass with cached Entur departures; live Entur not verified here |
| Fjord mask is derived from OSM geometry | Pass, 64.0 km² from six OSM bay centerlines |
| OSM graph enters a gated workflow with a cache label | Pass, `vegvesen_winter --osm` 7/7 gates |

## Open gaps, in order

### 1. PBF performance and full-region check

PBF ingest is built in `src/nbd/osm/pbf.py`. A Molde PBF built from the cached
elements gives the same graph hash `11f541bc…`. The full 247 MB Vestlandet PBF
is supported, but a full pass is slower than a clipped regional PBF. Time a
clipped PBF in CI and record the PBF SHA256, header timestamp, clip bbox and
filter version in the manifest. Keep Overpass as fallback, not as the only path.

### 2. Endpoint snap and NVDB references

The slice snaps to the nearest graph node, then overrides the destination to the
nearest ferry terminal. That is honest and labelled, but it is not a general
policy. Add a snap policy with max distance, road-class preference, component
check and a display offset. For Norwegian public roads, match NVDB reference
objects to OSM ways before snapping. Do not move official road attributes onto
OSM geometry without a recorded match score.

### 3. Time dependent routing and live Entur

The Entur join is built. It reads cached departures first, then the Entur
connector, and uses the next departure after the quay arrival. Live Entur was
not verified here. Next steps:

- Verify live Entur departures for Molde ferjekai and Furneset ferjekai.
- Use Frost or MET road weather to vary speed by road class, time of day and
  location. Keep the factor visible in the run record.
- Add time dependent A* or a small event graph for ferries, closures and queues.
- Pull Trafikkdata hourly counts where the route overlaps a station.

### 4. Graph semantics and validation

The graph splits at shared nodes and handles basic oneway tags. Still open:
turn restrictions, conditional access, seasonal closures, vehicle height and
weight limits, and legal vs default speeds. Add checks for disconnected
components, route snap distance, ferry access tags and suspicious edge lengths.
Keep class defaults in a separate column and count them in every report.

### 5. Visual quality and map truth

The plates use real OSM coastline, lakes, roads, the ferry way and a fjord mask.
The mask buffers six OSM `natural=bay` centerlines by 0.006 degrees, about 670 m.
The buffer width is a display assumption, not a survey. Open visual gaps:

- Replace the buffered bay mask with a real water polygon or an OpenMapTiles
  basemap when one is available offline.
- Embed or bundle Montserrat for offline SVG viewing. The current SVG names
  Montserrat and falls back to system sans serif. Local PNG QA previews loaded
  the Montserrat variable font.
- Move hand-set water label positions into a reviewed config file.
- Add a light print variant and a motion or PMTiles view for the console.
- Add label collision checks in tests so new places cannot cover the route.

### 6. Workflow integration

The trial `vegvesen_winter --osm` run is wired. It carries the OSM graph hash,
snapshot, attribution and a `cache` input label, and passes 7/7 gates. The flag
is off by default. Still open:

- Replace the highway-class priority mapping with a signed road priority list.
- Use turn-by-turn OSM routing in the VRP instead of straight-line distance
  between edge midpoints.
- Review the brief layout with the OSM input before enabling the flag by default.

## Immediate next steps

1. Time a clipped PBF in CI and record the PBF hash and header timestamp.
2. Verify live Entur departures for the Furneset - Molde crossing.
3. Replace the buffered bay mask with a real water polygon or OpenMapTiles.
4. Review the trial `vegvesen_winter --osm` brief and decide whether to enable it.
5. Commit source, tests and docs. Keep raw extracts, parquet outputs, SVG plates
   and PNG previews in ignored `out/` or release storage.
