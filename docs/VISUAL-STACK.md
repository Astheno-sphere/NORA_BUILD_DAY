# Visual stack — Cesium + GIS

One scene contract (`nora.scene/1.0`, `GET /api/scene/molde`) drives every renderer.
Numbers/geometry come only from twin artifacts on disk; missing artifact = unavailable, never invented.

| Renderer | Licence | Role | Network |
|---|---|---|---|
| CesiumJS | Apache-2.0 | 3D globe/twin, ellipsoid only (no ion token, no fake terrain) | CDN optional |
| deck.gl | MIT | 2.5D GeoJson/scatter layers | CDN optional |
| MapLibre GL JS | BSD-3-Clause | 2D map base (blank dark style, no tile dependency) | CDN optional |
| Offline canvas | — | road graph + route + coastline + transient scrubber | none |
| DuckDB spatial | MIT | SQL export (`scene.sql`, ST_Read) | optional dep |
| QGIS | GPL-2.0+ | desktop GIS consuming exported GeoJSON; not bundled | local |
| OSM data | ODbL 1.0 | graph/route/coastline, attribution shown | cache-labelled |

Layers: `road_graph` (all real OSM edges from graph.parquet), `route`, `coastline`,
transient frames (scenario estimate, ferry wait = headway/2, labelled).
Every layer carries provenance: source, OSM timestamp, fetched date, licence, graph hash, data_level=cache.

Auth: POST /api/run and /api/probe require `NBD_TOKEN` (Bearer or X-NBD-Token) when set;
non-loopback bind without token is refused.

Limits: Cesium/deck/MapLibre load from CDN (offline = canvas fallback); no terrain/buildings;
no Oslo slice yet; DuckDB not a hard dependency.
