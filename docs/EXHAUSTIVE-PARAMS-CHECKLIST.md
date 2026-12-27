# Exhaustive Params Checklist — Telemetry/Abhinav v2 (2026-12-27)

Rule: every row must appear on screen as FETCHED / DERIVED / PARTIAL / MISSING / NOT RUN. Absence = whipster FAIL. Identity: telemetry panels 01-08 + Abhinav poster(s), same numbers both grades.

## Place / GIS / OSM
OSM edges (highway/ref/name/surface/lanes/maxspeed/bridge/tunnel/oneway/length/centroid), buildings (height tag / levels×3m ESTIMATE / unknown never invented), water, landuse/natural/leisure, coastline flood-fill land/sea, place labels, scale, north, EPSG, bbox, kommune, fetched UTC.
## NVDB / traffic
540 AADT, 570 accidents (all-years + winter subset), 60 bridges, 581 tunnels, 105 speed — matched/total per edge; Trafikkdata points (locations PARTIAL, hourly volumes MISSING).
## Weather / triggers
MET temp/RH/wind/precip 24h, dew DERIVED + spread, 8 triggers, verdict readiness NOT dispatch, DATEX road-surface/friction MISSING (free account), Frost/ERA5 MISSING.
## Terrain / morphometrics
Kartverket DTM1 top-40 PARTIAL (all-edge MISSING), momepy area/compactness/elongation/height-known counts, QGIS GeoPackage layers + .qgs EPSG:25833, DuckDB spatial executed, PostGIS SQL+GiST written NOT executed (no server labelled).
## Decision machinery (panels 05-08, scenario-labelled)
05 Policy lab: 8 dose policies, Pareto risk/NOK/salt, frontier may be empty.
06 Surface: salt/water/ice/snow, friction μ, refreeze, bridge −1°C/tunnel +1°C, plough/wash-off/decay — uncalibrated proxy labelled.
07 Fleet/route audit: trucks/shift/hopper/brine/reload, depot loops, forbidden turns, missed jobs, failure delta, robust recourse, CVRP vs priority, ABSTAIN.
08 Mass/baseline/evidence: salt balance, hopper deficit, 1.4bn scale arithmetic, floors/cap/uplift, saving=null, paired-evidence ≥20, NB2 bounds, G0-G6/RUN_ID/verify strip.
## Missing data (label, never excuse omitting computable machinery)
DATEX, Frost/ERA5, R610 manual floors/clauses, residual/brine measured, ELRAPP ledger, real fleet/depot, measured friction, ENTSO-E, NVE HydAPI.
## Tools wired
matplotlib/canvas plates, Cesium/deck.gl/MapLibre scene, QGIS GPKG/.qgs, momepy, DuckDB spatial, PostGIS SQL. Licences on screen: OSM ODbL, NVDB/Trafikkdata NLOD, MET/Kartverket CC BY 4.0.
