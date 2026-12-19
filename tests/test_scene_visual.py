import json, os
import pytest
from nbd import scene as scene_mod
from nbd import web

def _fixture(tmp_path):
    base = tmp_path / "osm" / "molde"; base.mkdir(parents=True)
    (base / "manifest.json").write_text(json.dumps({
        "place": "Molde", "source": "OpenStreetMap via Overpass API",
        "source_timestamp_osm_base": "2026-12-16T11:11:06Z", "fetched_date": "2026-12-16",
        "licence": "ODbL 1.0", "attribution": "© OpenStreetMap contributors",
        "graph_hash": "abc123", "view_bbox_wgs84": [6.95, 62.635, 7.36, 62.778],
        "nodes": 2, "edges": 1, "ferry_edges": 0, "classes": {}}))
    (base / "route.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"role": "route_road"},
         "geometry": {"type": "LineString", "coordinates": [[7.15, 62.73], [7.16, 62.74]]}}]}))
    (base / "coastline.json").write_text(json.dumps([{"id": 1, "coords": [[7.1, 62.7], [7.2, 62.71]]}]))
    (base / "twin_state.csv").write_text(
        "elapsed_s,timestamp,lat,lon,edge_id,phase,speed_kmh,progress_m,progress_frac,stage_fraction,is_final\n"
        "0,2026-12-16T08:00:00+01:00,62.73,7.15,e1,road,40,0,0,0,False\n")
    import pyarrow as pa, pyarrow.parquet as pq
    pq.write_table(pa.table({"edge_id": ["e1"], "highway": ["primary"], "name": ["E39"],
                             "ferry": [False], "length_m": [100.0],
                             "geometry_json": [json.dumps([[7.15, 62.73], [7.16, 62.74]])]}),
                   base / "graph.parquet")
    return tmp_path

def test_scene_contract_real_layers(tmp_path):
    s = scene_mod.build_scene("molde", _fixture(tmp_path))
    assert s["available"] and s["schema"] == "nora.scene/1.0" and s["data_level"] == "cache"
    ids = {l["id"] for l in s["layers"]}
    assert {"road_graph", "route", "coastline"} <= ids
    assert all(l["provenance"]["licence"] == "ODbL 1.0" for l in s["layers"])
    assert s["transient"]["frame_count"] == 1
    assert {l["name"] for l in s["licences"]} >= {"CesiumJS", "deck.gl", "MapLibre GL JS", "DuckDB", "QGIS"}

def test_scene_missing_artifact_no_fake(tmp_path):
    s = scene_mod.build_scene("molde", tmp_path)
    assert s["available"] is False and "layers" not in s

def test_gis_export(tmp_path):
    s = scene_mod.build_scene("molde", _fixture(tmp_path))
    out = scene_mod.export_gis(s, tmp_path / "gis")
    assert {"road_graph.geojson", "route.geojson", "scene.sql"} <= set(out["written"])
    assert "ST_Read" in (tmp_path / "gis" / "scene.sql").read_text()

def test_nonloopback_requires_token(monkeypatch):
    monkeypatch.delenv("NBD_TOKEN", raising=False)
    with pytest.raises(ValueError):
        web.make_server("0.0.0.0", 0)

def test_scene_page_renderers_and_fallback():
    html = (web.WEBUI / "scene.html").read_text()
    for token in ("Cesium", "deck", "maplibre", "Offline canvas", "scrub", "ODbL"):
        assert token.lower() in html.lower()
