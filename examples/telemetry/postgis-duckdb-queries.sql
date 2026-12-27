-- Averoy spatial wiring: PostGIS (server) + DuckDB (local, executed 2026-12-27)
-- Source: averoy-telemetry-gis-2026-12-27.geojson / averoy-qgis-2026-12-27.gpkg
-- CRS: storage EPSG:4326, metric EPSG:25833. Heights unknown stay NULL.

-- ============ DuckDB (executed, venv-geo duckdb 2.0.0 + spatial) ============
-- INSTALL spatial; LOAD spatial;
-- SELECT layer, count(*) n FROM ST_Read('averoy-telemetry-gis-2026-12-27.geojson')
-- GROUP BY layer ORDER BY n DESC;
-- -> building 13956, road_edge 4657, landuse 966, water 256

-- ============ PostGIS load (needs server + ogr2ogr, NOT present on VM) ============
-- createdb nora && psql nora -c "CREATE EXTENSION postgis;"
-- ogr2ogr -f PostgreSQL PG:"dbname=nora" averoy-qgis-2026-12-27.gpkg \
--   -nln averoy_road_edge road_edge -a_srs EPSG:4326
-- (repeat per layer: building, building_momepy, water, landuse)

-- Metric geometry columns + indexes
ALTER TABLE averoy_road_edge ADD COLUMN geom_25833 geometry(LineString,25833);
UPDATE averoy_road_edge SET geom_25833 = ST_Transform(wkb_geometry,25833);
CREATE INDEX ON averoy_road_edge USING GIST (geom_25833);
ALTER TABLE averoy_building ADD COLUMN geom_25833 geometry(Polygon,25833);
UPDATE averoy_building SET geom_25833 = ST_Transform(wkb_geometry,25833);
CREATE INDEX ON averoy_building USING GIST (geom_25833);

-- Q1 readiness: top salting edges with all params
SELECT osm_id, ref, name, score, aadt_max, accidents, acc_winter,
       bridges_nvdb, speed_nvdb, length_m
FROM averoy_road_edge ORDER BY score DESC LIMIT 20;

-- Q2 buildings within 50 m of top-100 edges (exposure / splash / access)
SELECT count(DISTINCT b.osm_id) AS buildings_50m_top100,
       count(DISTINCT b.osm_id) FILTER (WHERE b.height_m IS NOT NULL) AS height_known
FROM averoy_building b
JOIN (SELECT geom_25833 FROM averoy_road_edge ORDER BY score DESC LIMIT 100) r
  ON ST_DWithin(b.geom_25833, r.geom_25833, 50);

-- Q3 bridge-deck edges first (freeze-first trigger)
SELECT osm_id, ref, name, score, bridges_nvdb, aadt_max
FROM averoy_road_edge WHERE bridges_nvdb > 0 ORDER BY score DESC;

-- Q4 morphometrics join (momepy layer): compact large footprints near roads
SELECT m.osm_id, m.area_m2, m.circular_compactness, m.height_m, m.height_source
FROM averoy_building_momepy m
WHERE m.area_m2 > 500 AND m.height_m IS NULL  -- height unknown, never invented
ORDER BY m.area_m2 DESC LIMIT 20;

-- Q5 network sanity: total road km by class
SELECT highway, count(*) edges, round(sum(ST_Length(geom_25833))/1000,1) km
FROM averoy_road_edge GROUP BY highway ORDER BY km DESC;
