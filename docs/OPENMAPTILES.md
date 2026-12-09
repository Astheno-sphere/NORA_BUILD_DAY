# OpenMapTiles in NORA_BUILD_DAY

Date: 2026-12-09

OpenMapTiles is the L0 `basemap_tiles` layer: Planetiler builds
OpenMapTiles-schema PMTiles for each company-problem place before the
event, so table maps, exploded views and path visualisations run offline
with no live tile service dependency.

- L0 Data Tree: `worlds/<place>/basemap_tiles/<place>.pmtiles` plus the
  amber-black style, precomputed and checksummed in the manifest.
- L1/L2 solvers and simulators consume attributed graph/state layers,
  never tile geometry.
- L4 Validate: manifest provenance and attribution enter report gates.
- L5 Present: tiles stage the decision card; numbers still come only
  from `report.json`.
- Attribution wherever tiles render:
  © OpenMapTiles © OpenStreetMap contributors.

Shared contract, manifest shape and acceptance gates live in
`docs/MAP_PACKAGE.md`; the executable planner and validator live in
computational_Logistics `skills/openmaptiles`. Architecture churn stays
frozen before 16 Dec: this layer is precomputed data, not a new runtime
dependency.
