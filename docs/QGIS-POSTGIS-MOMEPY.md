# QGIS / PostGIS / momepy / maps audit — 2026-12-27

Honest answer to "where's QGIS? PostGIS? momepy? maps?": **they were
named in plans, not wired.** Plates are matplotlib/canvas from GeoJSON.
This audit + artifacts wire what is feasible on this VM today.

## What was used before today
| Tool | Status before | Evidence |
|---|---|---|
| Maps (matplotlib/canvas) | USED | telemetry/Abhinav plates, HTML canvas hover |
| Cesium/deck.gl/MapLibre | PARTIAL | Molde sample + `/scene` CDN page, not in plates |
| QGIS | NOT USED | GeoJSON "QGIS-ready" claim only; no .qgs/.gpkg, no qgis binary on VM |
| PostGIS | NOT USED | no server, no psql/ogr2ogr on VM; DuckDB spatial mentioned |
| momepy | NOT USED | not installed anywhere; buildings drawn, never measured |
| DuckDB spatial | PARTIAL | SQL snippets in docs, not executed on Averoy |

Repo note: local clone `~/workspace/nora-main-test` is stale (ee6e590);
main b51f50b + PR #56 telemetry branch hold docs/scripts, still no
QGIS/PostGIS/momepy code. GPL: QGIS not bundled, project file only.

## Wired today (real Averoy data, fetched 2026-12-27)
Input `averoy-telemetry-gis-2026-12-27.geojson`: 19,835 features
(building 13,956 / road_edge 4,657 / landuse 966 / water 256), EPSG:4326.

1. **GeoPackage** `averoy-qgis-2026-12-27.gpkg` (12 MB, pyogrio):
   layers building, road_edge, landuse, water, building_momepy.
2. **QGIS project** `averoy-qgis-2026-12-27.qgs`: EPSG:25833 canvas,
   5 layers from the GPKG. Open in QGIS ≥3.34, style road_edge
   graduated by `score`, building categorised by `height_source`.
   Not screenshot-verified: no QGIS binary on VM. Honest limit.
3. **momepy 1.0.0** (installed into venv-geo today) morphometrics,
   EPSG:25833: area median 79.9 m², p90 203.1 m², circular
   compactness median 0.567, elongation median 0.713, corners,
   orientation, shared walls. Height-known 1,645 / unknown 12,311
   (never invented); volume proxy height-known only 2,290,573 m³.
   CSV + GPKG layer `building_momepy`.
4. **DuckDB spatial executed** (duckdb 2.0.0, venv-geo): ST_Read
   layer counts verified. Metric queries in SQL file.
5. **PostGIS SQL** `averoy-postgis-duckdb-queries-2026-12-27.sql`:
   load commands, EPSG:25833 geom columns, GiST indexes, Q1 top
   edges, Q2 buildings ≤50 m of top-100 edges (ST_DWithin),
   Q3 bridge-deck freeze-first, Q4 morphometrics join, Q5 road km
   by class. NOT executed: no PostGIS server on VM.

Reproduce: `venv-geo/bin/python build_qgis_postgis_momepy_averoy_2026-12-27.py`

## How each wires into the engine (next)
- **QGIS**: plate generator exports GPKG+QGS per place; Vegvesen
  opens, restyles, prints atlas. Add QML styles in PR #56 branch.
- **PostGIS**: when pilot server exists, ogr2ogr load per place,
  per-edge joins move from Python loops to ST_DWithin/ST_Transform;
  DATEX/Frost tables join by veglenke + time.
- **momepy**: building exposure/shadowing/wind-shelter params for
  surface physics (panels 06), tessellation for neighbourhood
  aggregates. Height-unknown stays unknown.
- **Maps**: deck.gl/MapLibre in HTML twin (offline tiles pending),
  Cesium terrain mesh still missing; canvas remains fallback.

Limits unchanged: readiness not dispatch, DATEX/Frost/R610/residual/
ELRAPP missing labelled, machinery scenario where stated.
