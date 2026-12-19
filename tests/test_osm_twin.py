"""Offline tests for the OSM twin slice on a tiny fixture."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from nbd.osm import timetable
from nbd.osm.extract import extract_slice, write_bundle
from nbd.osm.pbf import load_pbf
from nbd.osm.water import build_fjord_mask
from nbd.osm.graph import (
    GRAPH_SCHEMA_VERSION,
    OSM_ATTRIBUTION,
    OSM_LICENCE,
    NoRouteError,
    RoadGraph,
    parse_duration_s,
    parse_interval_s,
    parse_maxspeed,
    simulate_route,
)
from nbd.osm.render import GOLD, OXBLOOD, render_route_plate, render_transient_plate
from nbd.osm.twin import _pick_snapshots


def _way(wid: int, nodes: list[int], coords: list[tuple[float, float]], tags: dict) -> dict:
    return {
        "type": "way",
        "id": wid,
        "nodes": nodes,
        "geometry": [{"lat": lat, "lon": lon} for lon, lat in coords],
        "tags": tags,
    }


def _node(nid: int, lon: float, lat: float, tags: dict | None = None) -> dict:
    out = {"type": "node", "id": nid, "lon": lon, "lat": lat}
    if tags:
        out["tags"] = tags
    return out


def fixture_raw() -> dict:
    """Small connected graph with one intersection, one oneway, one ferry and water."""
    return {
        "osm3s": {"timestamp_osm_base": "2026-12-15T15:00:00Z"},
        "elements": [
            _node(1, 7.1000, 62.7000),
            _node(2, 7.1100, 62.7000),
            _node(3, 7.1200, 62.7000),
            _node(4, 7.1100, 62.7100),
            _node(5, 7.1250, 62.7000),
            _node(6, 7.1200, 62.6900),
            _node(7, 7.1250, 62.6880),
            _node(8, 7.1000, 62.7000, {"place": "town", "name": "Molde"}),
            _node(9, 7.1200, 62.6900, {"place": "hamlet", "name": "Furneset"}),
            _node(10, 7.1220, 62.6950),
            _way(10, [1, 2, 3], [(7.1000, 62.7000), (7.1100, 62.7000), (7.1200, 62.7000)],
                 {"highway": "primary", "name": "Main", "maxspeed": "50"}),
            _way(20, [4, 2], [(7.1100, 62.7100), (7.1100, 62.7000)],
                 {"highway": "residential", "name": "Side"}),
            _way(30, [3, 5], [(7.1200, 62.7000), (7.1250, 62.7000)],
                 {"highway": "unclassified", "name": "One Way", "oneway": "yes"}),
            _way(40, [3, 10, 6], [(7.1200, 62.7000), (7.1220, 62.6950), (7.1200, 62.6900)],
                 {"route": "ferry", "name": "Test Ferry", "duration": "00:10", "interval": "20",
                  "motorcar": "yes", "motor_vehicle": "yes"}),
            _way(50, [6, 7], [(7.1200, 62.6900), (7.1250, 62.6880)],
                 {"highway": "residential", "name": "Quay Road"}),
            _way(60, [101, 102, 103, 104, 101],
                 [(7.102, 62.692), (7.108, 62.692), (7.108, 62.697), (7.102, 62.697), (7.102, 62.692)],
                 {"natural": "water", "name": "Test Lake"}),
            _way(70, [201, 202], [(7.115, 62.680), (7.120, 62.685)],
                 {"natural": "coastline"}),
        ],
    }


def _write_pbf(raw: dict, path: Path) -> None:
    import osmium

    writer = osmium.SimpleWriter(str(path))
    for element in raw["elements"]:
        if element["type"] == "node":
            writer.add_node(osmium.osm.mutable.Node(
                id=int(element["id"]),
                location=osmium.osm.Location(float(element["lon"]), float(element["lat"])),
                tags=element.get("tags", {}),
            ))
    for element in raw["elements"]:
        if element["type"] == "way":
            writer.add_way(osmium.osm.mutable.Way(
                id=int(element["id"]),
                nodes=[int(n) for n in element.get("nodes", [])],
                tags=element.get("tags", {}),
            ))
    writer.close()


def fixture_bundle() -> dict:
    meta = {
        "endpoint": "https://overpass.openstreetmap.fr/api/interpreter",
        "source_url": "https://overpass.openstreetmap.fr/api/interpreter",
        "query": "fixture",
        "bbox_wgs84": [7.0, 62.63, 7.3, 62.8],
        "timestamp_osm_base": "2026-12-15T15:00:00Z",
        "sha256": "fixture-sha",
        "bytes": 1,
        "licence": OSM_LICENCE,
        "attribution": OSM_ATTRIBUTION,
        "data_level": "cache",
    }
    return extract_slice(fixture_raw(), meta)


def test_parsers_are_strict_and_labelled():
    assert parse_maxspeed({"maxspeed": "50"}, "primary") == (50.0, "osm_tag")
    assert parse_maxspeed({"maxspeed": "30 mph"}, "primary")[0] == pytest.approx(48.28032)
    assert parse_maxspeed({}, "residential") == (30.0, "class_default")
    assert parse_duration_s("00:35") == 35 * 60
    assert parse_duration_s("1:02:30") == 3750
    assert parse_interval_s("30") == 1800
    assert parse_interval_s("at_least:180") == 180 * 60


def test_extract_graph_splits_at_shared_nodes_and_keeps_sources():
    bundle = fixture_bundle()
    graph = bundle["graph"]
    manifest = bundle["manifest"]
    assert graph.graph_hash() == manifest["graph_hash"]
    assert manifest["licence"] == OSM_LICENCE
    assert manifest["attribution"] == OSM_ATTRIBUTION
    assert manifest["data_level"] == "cache"
    assert manifest["classes"]["ferry"] == 1
    assert manifest["water_polygons"] == 1
    assert manifest["coastline_ways"] == 1
    assert manifest["places"] == 2

    main_edges = sorted((e for e in graph.edges if e.way_id == 10), key=lambda e: e.edge_id)
    assert [e.edge_id for e in main_edges] == ["w10:000", "w10:001"]
    assert all(e.maxspeed_source == "osm_tag" and e.maxspeed_kmh == 50.0 for e in main_edges)
    side = next(e for e in graph.edges if e.way_id == 20)
    assert side.maxspeed_source == "class_default" and side.maxspeed_kmh == 30.0
    ferry = next(e for e in graph.edges if e.ferry)
    assert ferry.maxspeed_source == "osm_duration"
    assert ferry.freeflow_s == pytest.approx(600.0, rel=0.02)
    assert ferry.headway_s == 1200.0
    assert len(ferry.geometry) == 3

    again = extract_slice(fixture_raw(), {"endpoint": "fixture", "sha256": "fixture-sha", "data_level": "cache"})
    assert again["graph"].graph_hash() == graph.graph_hash()


def test_parquet_roundtrip_keeps_graph_hash(tmp_path):
    bundle = fixture_bundle()
    paths = write_bundle(tmp_path, bundle)
    reloaded = RoadGraph.from_parquet(paths["graph"], manifest=bundle["manifest"])
    assert reloaded.graph_hash() == bundle["graph"].graph_hash()
    assert len(reloaded.edges) == len(bundle["graph"].edges)
    assert json.loads(paths["manifest"].read_text(encoding="utf-8"))["graph_hash"] == bundle["graph"].graph_hash()


def test_route_uses_graph_edges_and_ferry_geometry():
    bundle = fixture_bundle()
    graph = bundle["graph"]
    route = graph.route((7.1000, 62.7000), (7.1200, 62.6900), start_label="Molde", end_label="Furneset")
    phases = [e["phase"] for e in route["edges"]]
    assert phases.count("ferry") == 1
    assert phases[0] == "road"
    assert route["ferry_m"] > 0 and route["road_m"] > 0
    assert route["ferry_wait_s"] == pytest.approx(600.0, abs=1.0)
    assert route["duration_s"] == pytest.approx(route["drive_s"] + route["ferry_s"], rel=1e-9)
    assert route["total_s"] == pytest.approx(route["duration_s"] + route["ferry_wait_s"], rel=1e-9)
    # Ferry geometry keeps the OSM middle bend; no straight sea line.
    ferry_seg = next(s for s in route["segments"] if s["phase"] == "ferry")
    assert ferry_seg["coords"] == [[7.12, 62.7], [7.122, 62.695], [7.12, 62.69]]
    assert len(ferry_seg["coords"]) == 3
    # The road portion starts on Main and reaches node 3.
    assert route["path"][0] == 1
    assert route["path"][-1] == 6
    assert all(e["length_m"] > 0 for e in route["edges"])


def test_oneway_closed_edge_and_ferry_closure():
    graph = fixture_bundle()["graph"]
    # Oneway edge 3 -> 5 exists; 5 -> 3 does not.
    forward = graph.route((7.1200, 62.7000), (7.1250, 62.7000))
    assert forward["edges"][0]["edge_id"] == "w30:000"
    with pytest.raises(NoRouteError):
        graph.route((7.1250, 62.7000), (7.1200, 62.7000))
    # Closed edge cuts the only road to the ferry.
    with pytest.raises(NoRouteError):
        graph.route((7.1000, 62.7000), (7.1200, 62.6900), closed_edges={"w10:000"})
    with pytest.raises(NoRouteError):
        graph.route((7.1000, 62.7000), (7.1200, 62.6900), avoid_ferries=True)


def test_winter_factor_changes_road_only():
    graph = fixture_bundle()["graph"]
    base = graph.route((7.1000, 62.7000), (7.1200, 62.6900), speed_factor=1.0)
    winter = graph.route((7.1000, 62.7000), (7.1200, 62.6900), speed_factor=0.8)
    assert winter["drive_s"] == pytest.approx(base["drive_s"] / 0.8, rel=1e-6)
    assert winter["ferry_s"] == pytest.approx(base["ferry_s"], rel=1e-9)
    assert winter["total_s"] > base["total_s"]


def test_simulate_route_has_time_states_and_wait_phase():
    graph = fixture_bundle()["graph"]
    route = graph.route((7.1000, 62.7000), (7.1200, 62.6900))
    states = simulate_route(route, departure="2026-12-16T08:00:00+01:00", dt_s=30.0)
    assert len(states) == int(route["total_s"] // 30.0) + 2
    assert states.iloc[0]["elapsed_s"] == 0.0
    assert states.iloc[0]["timestamp"] == "2026-12-16T08:00:00+01:00"
    assert bool(states.iloc[-1]["is_final"])
    assert states.iloc[-1]["elapsed_s"] == pytest.approx(route["total_s"], abs=0.01)
    assert set(states["phase"]) == {"road", "ferry_wait", "ferry"}
    wait = states[states["phase"] == "ferry_wait"]
    assert (wait["speed_kmh"] == 0).all()
    assert wait["lon"].nunique() == 1 and wait["lat"].nunique() == 1
    ferry = states[states["phase"] == "ferry"]
    assert (ferry["speed_kmh"] > 0).all()
    # Deterministic replay and override wait.
    assert states.equals(simulate_route(route, departure="2026-12-16T08:00:00+01:00", dt_s=30.0))
    shorter = simulate_route(route, departure="2026-12-16T08:00:00+01:00", dt_s=30.0, wait_override_s=120.0)
    assert shorter.iloc[-1]["elapsed_s"] == pytest.approx(route["total_s"] - 480.0, abs=0.01)
    with pytest.raises(ValueError):
        simulate_route(route, dt_s=0)


def test_snapshots_cover_departure_wait_ferry_arrival():
    graph = fixture_bundle()["graph"]
    route = graph.route((7.1000, 62.7000), (7.1200, 62.6900))
    states = simulate_route(route)
    snaps = _pick_snapshots(states, route, "Molde", "Furneset")
    assert len(snaps) == 4
    assert [s[1]["phase"] for s in snaps] == ["road", "ferry_wait", "ferry", "ferry"]
    assert snaps[0][1]["elapsed_s"] == 0.0
    assert snaps[-1][1]["is_final"]


def test_render_plates_are_deterministic_and_carry_attribution():
    bundle = fixture_bundle()
    graph = bundle["graph"]
    route = graph.route((7.1000, 62.7000), (7.1200, 62.6900), start_label="Molde", end_label="Furneset")
    states = simulate_route(route)
    context = {
        "manifest": bundle["manifest"],
        "water": bundle["water"],
        "coastline": bundle["coastline"],
        "places": bundle["places"],
        "departure": "2026-12-16T08:00:00+01:00",
        "view_bbox": (7.0, 62.63, 7.3, 62.8),
    }
    plate = render_route_plate(graph, route, context)
    again = render_route_plate(graph, route, context)
    assert plate == again
    assert plate.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<svg" in plate and "</svg>" in plate
    assert "<script" not in plate.lower()
    assert OSM_ATTRIBUTION in plate and OSM_LICENCE in plate
    assert GOLD in plate and OXBLOOD in plate
    assert "Molde → Furneset" in plate
    assert "FERRY" in plate
    assert "class default" in plate
    assert "Graph hash" not in plate  # not accidentally a placeholder
    assert "graph sha256" in plate
    assert "Not a measured trip" in plate

    snaps = _pick_snapshots(states, route, "Molde", "Furneset")
    transient = render_transient_plate(graph, route, states, snaps, context)
    assert transient == render_transient_plate(graph, route, states, snaps, context)
    assert "TRANSIENT STATE" in transient
    assert "Quay wait" in transient and "Mid-crossing" in transient and "Arrival" in transient
    assert "twin_state.parquet" in transient
    assert "Timetable is not connected" in transient
    assert OSM_ATTRIBUTION in transient and OSM_LICENCE in transient
    assert "<script" not in transient.lower()


def test_ferry_terminal_snap_helper():
    from nbd.osm.twin import _nearest_ferry_terminal

    graph = fixture_bundle()["graph"]
    near = _nearest_ferry_terminal(graph, (7.1201, 62.6901))
    assert near is not None and near[0] == 6 and near[1] < 100
    assert _nearest_ferry_terminal(graph, (7.3000, 62.8000)) is None


def test_fixture_run_slice_end_to_end(tmp_path):
    from nbd.osm.twin import run_slice

    raw_path = tmp_path / "raw.json"
    meta_path = tmp_path / "meta.json"
    raw_path.write_text(json.dumps(fixture_raw()), encoding="utf-8")
    meta_path.write_text(json.dumps({
        "endpoint": "fixture",
        "query": "fixture",
        "bbox_wgs84": [7.0, 62.63, 7.3, 62.8],
        "timestamp_osm_base": "2026-12-15T15:00:00Z",
        "sha256": "fixture-sha",
        "bytes": 1,
        "data_level": "cache",
    }), encoding="utf-8")
    result = run_slice(tmp_path / "out", raw_path=raw_path, meta_path=meta_path,
                       graph_bbox=(7.0, 62.63, 7.3, 62.8), view_bbox=(7.0, 62.63, 7.3, 62.8),
                       timetable=False)
    out = tmp_path / "out"
    for name in ("graph.parquet", "manifest.json", "twin_state.parquet", "twin_state.csv",
                 "route.json", "route.geojson", "route_plate.svg", "transient_plate.svg",
                 "twin_manifest.json"):
        assert (out / name).exists(), name
    tm = json.loads((out / "twin_manifest.json").read_text(encoding="utf-8"))
    assert tm["graph_hash"] == result["manifest"]["graph_hash"]
    assert tm["data_level"] == "cache"
    assert tm["licence"] == "ODbL 1.0"
    assert tm["scenarios"]["ferry_closed"]["reachable"] is False
    st = pd.read_parquet(out / "twin_state.parquet")
    assert len(st) == tm["transient"]["rows"]
    assert set(st["phase"]) == {"road", "ferry_wait", "ferry"}
    gj = json.loads((out / "route.geojson").read_text(encoding="utf-8"))
    roles = {f["properties"]["role"] for f in gj["features"]}
    assert roles == {"route_road", "route_ferry", "start", "end"}
    # Determinism: second run writes identical graph, state and plate bytes.
    second = run_slice(tmp_path / "out2", raw_path=raw_path, meta_path=meta_path,
                       graph_bbox=(7.0, 62.63, 7.3, 62.8), view_bbox=(7.0, 62.63, 7.3, 62.8),
                       timetable=False)
    for name in ("graph.parquet", "twin_state.parquet", "route_plate.svg", "transient_plate.svg"):
        assert (out / name).read_bytes() == (tmp_path / "out2" / name).read_bytes(), name
    assert second["manifest"]["transient"]["rows"] == tm["transient"]["rows"]


def test_pbf_ingest_matches_overpass_fixture(tmp_path):
    pbf = tmp_path / "fixture.osm.pbf"
    _write_pbf(fixture_raw(), pbf)
    raw, meta = load_pbf(pbf, bbox=(7.0, 62.63, 7.3, 62.8), context_bbox=(7.0, 62.63, 7.3, 62.8))
    bundle = extract_slice(raw, meta, graph_bbox=(7.0, 62.63, 7.3, 62.8),
                           view_bbox=(7.0, 62.63, 7.3, 62.8))
    assert bundle["graph"].graph_hash() == fixture_bundle()["graph"].graph_hash()
    assert meta["source"] == "OpenStreetMap via Geofabrik PBF"
    assert meta["pbf_sha256"] and meta["pbf_header_timestamp"]
    assert bundle["manifest"]["source_kind"] == "pbf"
    assert bundle["manifest"]["pbf_sha256"] == meta["pbf_sha256"]


def test_fjord_mask_from_bay_centerline():
    mask = build_fjord_mask(
        [{"id": 1, "coords": [[7.0, 62.7], [7.3, 62.7]]}],
        (7.0, 62.63, 7.3, 62.8),
        seed_points=[(7.15, 62.702)],
        land_points=[(7.15, 62.79)],
    )
    assert len(mask) == 1
    assert mask[0]["kind"] == "sea"
    assert mask[0]["area_km2"] > 0
    assert mask[0]["rings"]
    assert mask[0]["buffer_deg"] > 0


def test_timetable_join_sets_wait(monkeypatch, tmp_path):
    df = pd.DataFrame([
        {"service_journey_id": "a", "line": "1070", "destination": "Furneset",
         "aimed_utc": pd.Timestamp("2026-12-16T07:10:00Z"),
         "expected_utc": pd.Timestamp("2026-12-16T07:10:00Z"), "realtime": False, "delay_s": 0.0},
        {"service_journey_id": "b", "line": "1070", "destination": "Furneset",
         "aimed_utc": pd.Timestamp("2026-12-16T07:30:00Z"),
         "expected_utc": pd.Timestamp("2026-12-16T07:30:00Z"), "realtime": True, "delay_s": 0.0},
    ])
    monkeypatch.setattr(timetable.live, "entur_departures", lambda stop, n: (df, "live"))
    out = timetable.next_departure(
        timetable.MOLDE_FERRY_STOP,
        datetime(2026, 12, 16, 7, 0, tzinfo=timezone.utc),
        cache_path=tmp_path / "entur.json",
    )
    assert out is not None
    assert out["wait_s"] == 600.0
    assert out["line"] == "1070"
    assert out["status"] == "joined"


def test_run_slice_joins_timetable(monkeypatch, tmp_path):
    from nbd.osm.twin import run_slice

    raw_path = tmp_path / "raw.json"
    meta_path = tmp_path / "meta.json"
    raw_path.write_text(json.dumps(fixture_raw()), encoding="utf-8")
    meta_path.write_text(json.dumps({
        "endpoint": "fixture", "query": "fixture", "bbox_wgs84": [7.0, 62.63, 7.3, 62.8],
        "timestamp_osm_base": "2026-12-15T15:00:00Z", "sha256": "fixture-sha", "bytes": 1,
        "data_level": "cache",
    }), encoding="utf-8")
    monkeypatch.setattr("nbd.osm.twin.timetable_for_route", lambda *a, **k: {
        "status": "joined", "source": "cache", "stop_place_id": timetable.MOLDE_FERRY_STOP,
        "line": "1070", "destination": "Furneset", "departure_utc": "2026-12-16T07:02:00+00:00",
        "wait_s": 120.0, "realtime": False,
    })
    result = run_slice(tmp_path / "out", raw_path=raw_path, meta_path=meta_path,
                       graph_bbox=(7.0, 62.63, 7.3, 62.8), view_bbox=(7.0, 62.63, 7.3, 62.8),
                       timetable=True, timetable_cache=tmp_path / "entur.json")
    assert result["route"]["ferry_wait_s"] == 120.0
    assert result["manifest"]["route"]["wait_policy"].startswith("Entur timetable")
    assert result["manifest"]["route"]["timetable"]["status"] == "joined"


def test_vegvesen_winter_uses_osm_graph(tmp_path):
    from nbd.solutions.vegvesen_winter import run

    bundle = fixture_bundle()
    paths = write_bundle(tmp_path, bundle)
    result = run(use_osm=True, n_segments=3, n_trucks=2, fast=True,
                 osm_graph_path=str(paths["graph"]), osm_manifest_path=str(paths["manifest"]))
    assert any(item["key"] == "osm_graph" and item["level"] == "cache" for item in result.data_inputs)
    assert result.table is not None and len(result.table) == 3
    assert result.table["segment"].astype(str).str.startswith("w").all()
