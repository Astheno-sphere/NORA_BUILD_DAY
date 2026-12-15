"""Orchestrate the Molde OSM twin slice from cached data to plates."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from .extract import CONTEXT_BBOX, FETCH_BBOX, VIEW_BBOX, extract_slice, load_raw, write_bundle
from .graph import OSM_ATTRIBUTION, OSM_LICENCE, NoRouteError, RoadGraph, haversine_m, simulate_route
from .pbf import load_pbf
from .render import render_route_plate, render_transient_plate
from .timetable import MOLDE_FERRY_STOP, TIMETABLE_CACHE, timetable_for_route
from .water import build_fjord_mask

SLICE_SCHEMA = "osm-twin.slice/1.0"
DEFAULT_RAW = Path(".cache/osm/molde_overpass_raw.json")
DEFAULT_META = Path(".cache/osm/molde_overpass_meta.json")
DEFAULT_OUT = Path("out/osm/molde")
SCENARIO_SPEED_FACTOR = 0.85
SCENARIO_DEPARTURE = "2026-12-16T08:00:00+01:00"
SCENARIO_DT_S = 30.0


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _place_lookup(places: list[dict[str, Any]], name: str) -> dict[str, Any]:
    matches = [p for p in places if str(p.get("name", "")).lower() == name.lower()]
    if not matches:
        raise KeyError(f"place {name!r} not found in OSM extract")
    rank = {"city": 1, "town": 1, "village": 2, "suburb": 2, "hamlet": 4, "locality": 5}
    matches.sort(key=lambda p: (rank.get(str(p.get("place", "")), 7), p.get("lon", 0.0), p.get("lat", 0.0)))
    return matches[0]


def _nearest_ferry_terminal(graph: RoadGraph, coord: tuple[float, float], max_m: float = 1500.0) -> tuple[int, float] | None:
    ferry_nodes = sorted({e.from_node for e in graph.edges if e.ferry} | {e.to_node for e in graph.edges if e.ferry})
    if not ferry_nodes:
        return None
    best = min(((haversine_m(coord, graph.nodes[node]), node) for node in ferry_nodes), key=lambda item: (item[0], item[1]))
    if best[0] <= max_m:
        return best[1], best[0]
    return None


def _state_at(states: pd.DataFrame, seconds: float) -> dict[str, Any]:
    idx = (states["elapsed_s"].astype(float) - float(seconds)).abs().idxmin()
    return states.loc[idx].to_dict()


def _pick_snapshots(states: pd.DataFrame, route: dict[str, Any], start_label: str, end_label: str) -> list[tuple[str, dict[str, Any]]]:
    departure = states.iloc[0].to_dict()
    wait_rows = states[states["phase"] == "ferry_wait"]
    ferry_rows = states[states["phase"] == "ferry"]
    snapshots: list[tuple[str, dict[str, Any]]] = [
        (f"Departure · {start_label}", departure),
    ]
    if not wait_rows.empty:
        wait_pick = wait_rows.iloc[len(wait_rows) // 2].to_dict()
        snapshots.append((f"Quay wait · {start_label} terminal", wait_pick))
    else:
        snapshots.append((f"Before ferry · {start_label}", _state_at(states, float(route["drive_s"]))))
    if not ferry_rows.empty:
        ferry_pick = ferry_rows.iloc[len(ferry_rows) // 2].to_dict()
        snapshots.append(("Mid-crossing · OSM ferry way", ferry_pick))
    else:
        snapshots.append(("Mid-route", _state_at(states, float(route["total_s"]) * 0.5)))
    arrival = states.iloc[-1].to_dict()
    snapshots.append((f"Arrival · {end_label}", arrival))
    return snapshots


def _route_geojson(route: dict[str, Any], manifest: dict[str, Any], start_label: str, end_label: str) -> dict[str, Any]:
    road_lines = [s["coords"] for s in route["segments"] if s["phase"] == "road"]
    ferry_lines = [s["coords"] for s in route["segments"] if s["phase"] == "ferry"]

    def line_feature(role: str, lines: list[list[list[float]]], description: str) -> dict[str, Any]:
        geometry: dict[str, Any]
        if len(lines) == 1:
            geometry = {"type": "LineString", "coordinates": lines[0]}
        else:
            geometry = {"type": "MultiLineString", "coordinates": lines}
        return {
            "type": "Feature",
            "properties": {
                "role": role,
                "description": description,
                "source": manifest.get("source") or "OpenStreetMap via Overpass API",
                "source_kind": manifest.get("source_kind"),
                "licence": OSM_LICENCE,
                "attribution": OSM_ATTRIBUTION,
                "source_timestamp_osm_base": manifest.get("source_timestamp_osm_base"),
                "pbf_sha256": manifest.get("pbf_sha256"),
                "graph_hash": manifest.get("graph_hash"),
                "geometry_source": "graph edge geometry",
                "data_level": manifest.get("data_level", "cache"),
            },
            "geometry": geometry,
        }

    features = [
        line_feature("route_road", road_lines, "Road legs on split OSM graph edges"),
        line_feature("route_ferry", ferry_lines, "Ferry leg on the OSM Furneset - Molde ferry way"),
        {
            "type": "Feature",
            "properties": {
                "role": "start",
                "name": start_label,
                "source": "OSM place node snapped to nearest graph node",
                "licence": OSM_LICENCE,
                "attribution": OSM_ATTRIBUTION,
                "graph_hash": manifest.get("graph_hash"),
            },
            "geometry": {"type": "Point", "coordinates": [route["from"]["lon"], route["from"]["lat"]]},
        },
        {
            "type": "Feature",
            "properties": {
                "role": "end",
                "name": end_label,
                "source": "OSM place node snapped to nearest graph node",
                "licence": OSM_LICENCE,
                "attribution": OSM_ATTRIBUTION,
                "graph_hash": manifest.get("graph_hash"),
            },
            "geometry": {"type": "Point", "coordinates": [route["to"]["lon"], route["to"]["lat"]]},
        },
    ]
    return {
        "type": "FeatureCollection",
        "name": "nora_osm_molde_route",
        "metadata": {
            "description": "Route on real OSM graph edges with ferry leg on OSM ferry geometry",
            "source": manifest.get("source") or "OpenStreetMap via Overpass API",
            "source_kind": manifest.get("source_kind"),
            "licence": OSM_LICENCE,
            "attribution": OSM_ATTRIBUTION,
            "source_timestamp_osm_base": manifest.get("source_timestamp_osm_base"),
            "pbf_sha256": manifest.get("pbf_sha256"),
            "graph_hash": manifest.get("graph_hash"),
        },
        "features": features,
    }


def run_slice(
    out_dir: str | Path = DEFAULT_OUT,
    *,
    raw_path: str | Path = DEFAULT_RAW,
    meta_path: str | Path = DEFAULT_META,
    pbf_path: str | Path | None = None,
    start_name: str = "Molde",
    end_name: str = "Furneset",
    departure: str = SCENARIO_DEPARTURE,
    speed_factor: float = SCENARIO_SPEED_FACTOR,
    dt_s: float = SCENARIO_DT_S,
    graph_bbox: tuple[float, float, float, float] = FETCH_BBOX,
    view_bbox: tuple[float, float, float, float] = VIEW_BBOX,
    timetable: bool = True,
    timetable_cache: str | Path = TIMETABLE_CACHE,
    timetable_stop_id: str = MOLDE_FERRY_STOP,
) -> dict[str, Any]:
    """Extract, route, simulate and render one reproducible slice."""
    if pbf_path is not None:
        raw, meta = load_pbf(pbf_path, bbox=graph_bbox, context_bbox=CONTEXT_BBOX)
    else:
        raw, meta = load_raw(raw_path, meta_path)
    bundle = extract_slice(raw, meta, graph_bbox=graph_bbox, view_bbox=view_bbox)
    graph: RoadGraph = bundle["graph"]
    manifest = dict(bundle["manifest"])
    manifest["view_bbox_wgs84"] = list(view_bbox)
    manifest["graph_bbox_wgs84"] = list(graph_bbox)
    graph.manifest = manifest
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    places = bundle["places"]
    start_place = _place_lookup(places, start_name)
    end_place = _place_lookup(places, end_name)
    start_ll = (start_place["lon"], start_place["lat"])
    end_ll = (end_place["lon"], end_place["lat"])
    start_node = graph.nearest_node(*start_ll)
    end_node = graph.nearest_node(*end_ll)
    endpoint_policy = "nearest graph node to OSM place node"
    terminal = _nearest_ferry_terminal(graph, end_ll)
    if terminal is not None and terminal[0] != start_node:
        end_node = terminal[0]
        endpoint_policy = "end snapped to nearest OSM ferry terminal (clean crossing endpoint)"
    base_route = graph.route(
        start_node,
        end_node,
        speed_factor=speed_factor,
        ferry_wait_s=0.0,
        start_label=start_name,
        end_label=end_name,
    )
    if timetable:
        timetable_info = timetable_for_route(
            base_route,
            departure,
            stop_place_id=timetable_stop_id,
            cache_path=timetable_cache,
        )
    else:
        timetable_info = {
            "status": "disabled",
            "source": "none",
            "stop_place_id": timetable_stop_id,
            "wait_s": None,
            "reason": "timetable flag off",
        }
    wait_s = timetable_info.get("wait_s") if timetable_info.get("status") == "joined" else None
    route = graph.route(
        start_node,
        end_node,
        speed_factor=speed_factor,
        ferry_wait_s=wait_s,
        start_label=start_name,
        end_label=end_name,
    )
    route["timetable"] = timetable_info
    route["wait_policy"] = (
        "Entur timetable: next departure after quay arrival"
        if wait_s is not None
        else "OSM interval / 2 (expected wait assumption)"
    )
    reference_route = graph.route(
        start_node,
        end_node,
        speed_factor=1.0,
        ferry_wait_s=wait_s,
        start_label=start_name,
        end_label=end_name,
    )
    scenarios: dict[str, Any] = {
        "winter_scenario": {
            "speed_factor": speed_factor,
            "distance_km": round(route["distance_m"] / 1000.0, 3),
            "drive_min": round(route["drive_s"] / 60.0, 2),
            "ferry_min": round(route["ferry_s"] / 60.0, 2),
            "ferry_wait_min": round(route["ferry_wait_s"] / 60.0, 2),
            "total_min": round(route["total_s"] / 60.0, 2),
            "label": "Scenario estimate on OSM geometry; not a measured trip",
        },
        "reference_no_winter": {
            "speed_factor": 1.0,
            "distance_km": round(reference_route["distance_m"] / 1000.0, 3),
            "drive_min": round(reference_route["drive_s"] / 60.0, 2),
            "ferry_min": round(reference_route["ferry_s"] / 60.0, 2),
            "ferry_wait_min": round(reference_route["ferry_wait_s"] / 60.0, 2),
            "total_min": round(reference_route["total_s"] / 60.0, 2),
            "label": "Reference with factor 1.00; speed limits still include class defaults",
        },
    }
    try:
        no_ferry = graph.route(
            start_node,
            end_node,
            speed_factor=speed_factor,
            avoid_ferries=True,
            start_label=start_name,
            end_label=end_name,
        )
        scenarios["ferry_closed"] = {
            "reachable": True,
            "distance_km": round(no_ferry["distance_m"] / 1000.0, 3),
            "total_min": round(no_ferry["total_s"] / 60.0, 2),
            "label": "Route with ferry edges removed",
        }
    except NoRouteError:
        scenarios["ferry_closed"] = {
            "reachable": False,
            "distance_km": None,
            "total_min": None,
            "label": "No road-only route in this extract when ferry edges are removed",
        }

    ferry_segments = [s for s in route["segments"] if s["phase"] == "ferry"]
    sea_seed = None
    if ferry_segments:
        mid_seg = ferry_segments[len(ferry_segments) // 2]
        mid_coords = mid_seg["coords"]
        sea_seed = tuple(mid_coords[len(mid_coords) // 2])
    sea_mask = build_fjord_mask(bundle["bays"], view_bbox, seed_points=[sea_seed] if sea_seed else None,
                                land_points=[start_ll])
    if sea_mask:
        bundle["water"] = list(bundle["water"]) + sea_mask
        manifest["sea_mask_polygons"] = len(sea_mask)
        manifest["sea_mask_area_km2"] = round(sum(float(p.get("area_km2") or 0.0) for p in sea_mask), 3)
        manifest["sea_mask_source"] = "OSM natural=bay centerlines, buffered"
    else:
        manifest["sea_mask_polygons"] = 0
        manifest["sea_mask_area_km2"] = 0.0
        manifest["sea_mask_source"] = "none; coastline linework only"
    bundle["manifest"] = manifest
    graph.manifest = manifest
    paths = write_bundle(out, bundle)

    states = simulate_route(route, departure=departure, dt_s=dt_s)
    state_parquet = out / "twin_state.parquet"
    state_csv = out / "twin_state.csv"
    states.to_parquet(state_parquet, index=False)
    states.to_csv(state_csv, index=False)

    route_json_path = out / "route.json"
    route_json_path.write_text(
        json.dumps(route, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    route_geojson_path = out / "route.geojson"
    route_geojson = _route_geojson(route, manifest, start_name, end_name)
    route_geojson_path.write_text(
        json.dumps(route_geojson, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    snapshots = _pick_snapshots(states, route, start_name, end_name)
    context = {
        "manifest": manifest,
        "water": bundle["water"],
        "coastline": bundle["coastline"],
        "places": places,
        "departure": departure,
        "view_bbox": view_bbox,
        "title": f"{start_name} → {end_name}",
        "subtitle": f"Road from {start_name} centre + OSM ferry way to {end_name} ferry terminal",
    }
    route_svg = render_route_plate(graph, route, context)
    transient_svg = render_transient_plate(graph, route, states, snapshots, context)
    plate_path = out / "route_plate.svg"
    transient_path = out / "transient_plate.svg"
    plate_path.write_text(route_svg, encoding="utf-8")
    transient_path.write_text(transient_svg, encoding="utf-8")

    twin_manifest = {
        "schema_version": SLICE_SCHEMA,
        "slice": "S1 Molde vertical slice",
        "place": manifest.get("place"),
        "geometry_source": manifest.get("source") or "OpenStreetMap via Overpass API",
        "source_kind": manifest.get("source_kind"),
        "source_endpoint": manifest.get("source_endpoint"),
        "source_url": manifest.get("source_url"),
        "source_timestamp_osm_base": manifest.get("source_timestamp_osm_base"),
        "raw_sha256": manifest.get("raw_sha256"),
        "pbf_path": manifest.get("pbf_path"),
        "pbf_sha256": manifest.get("pbf_sha256"),
        "pbf_bytes": manifest.get("pbf_bytes"),
        "pbf_header_timestamp": manifest.get("pbf_header_timestamp"),
        "source_bbox_wgs84": manifest.get("source_bbox_wgs84"),
        "view_bbox_wgs84": list(view_bbox),
        "licence": OSM_LICENCE,
        "attribution": OSM_ATTRIBUTION,
        "data_level": manifest.get("data_level", "cache"),
        "graph_schema": manifest.get("graph_schema"),
        "graph_hash": manifest.get("graph_hash"),
        "graph_stats": {
            "nodes": manifest.get("nodes"),
            "edges": manifest.get("edges"),
            "ferry_edges": manifest.get("ferry_edges"),
            "maxspeed_sources": manifest.get("maxspeed_sources"),
            "water_polygons": manifest.get("water_polygons"),
            "coastline_ways": manifest.get("coastline_ways"),
            "bay_centerlines": manifest.get("bay_centerlines"),
            "sea_mask_polygons": manifest.get("sea_mask_polygons"),
            "sea_mask_area_km2": manifest.get("sea_mask_area_km2"),
            "places": manifest.get("places"),
        },
        "route": {
            "from": route["from"],
            "to": route["to"],
            "distance_km": round(route["distance_m"] / 1000.0, 3),
            "road_km": round(route["road_m"] / 1000.0, 3),
            "ferry_km": round(route["ferry_m"] / 1000.0, 3),
            "drive_min": round(route["drive_s"] / 60.0, 2),
            "ferry_min": round(route["ferry_s"] / 60.0, 2),
            "ferry_wait_min": round(route["ferry_wait_s"] / 60.0, 2),
            "total_min": round(route["total_s"] / 60.0, 2),
            "edge_count": len(route["edges"]),
            "endpoint_policy": endpoint_policy,
            "wait_policy": route["wait_policy"],
            "timetable": route.get("timetable"),
            "segments": [s["phase"] for s in route["segments"]],
            "route_sha256": _sha256_text(json.dumps(route, sort_keys=True, separators=(",", ":"))),
        },
        "scenarios": scenarios,
        "transient": {
            "departure": departure,
            "dt_s": dt_s,
            "rows": int(len(states)),
            "columns": list(states.columns),
            "phases": sorted(states["phase"].unique().tolist()),
            "first_row": states.iloc[0].to_dict(),
            "last_row": states.iloc[-1].to_dict(),
            "state_parquet_sha256": _sha256_file(state_parquet),
            "state_csv_sha256": _sha256_file(state_csv),
        },
        "assumptions": [
            f"Winter road speed factor {speed_factor:.2f} (scenario)",
            "Untagged maxspeed uses road-class default (scenario)",
            "Ferry duration from OSM duration tag",
            route["wait_policy"],
            "Departure time is a scenario input; timetable is joined when Entur data is available",
            endpoint_policy,
            "Sea mask buffers OSM natural=bay centerlines; buffer width is a display assumption",
            "Not a measured trip and not company evidence",
        ],
        "files": {
            "graph_parquet": "graph.parquet",
            "graph_manifest": "manifest.json",
            "places": "places.json",
            "water": "water.json",
            "coastline": "coastline.json",
            "route_json": "route.json",
            "route_geojson": "route.geojson",
            "twin_state_parquet": "twin_state.parquet",
            "twin_state_csv": "twin_state.csv",
            "route_plate": "route_plate.svg",
            "transient_plate": "transient_plate.svg",
        },
        "file_checksums": {
            "graph.parquet": _sha256_file(paths["graph"]),
            "manifest.json": _sha256_file(paths["manifest"]),
            "route_plate.svg": _sha256_file(plate_path),
            "transient_plate.svg": _sha256_file(transient_path),
            "route.geojson": _sha256_file(route_geojson_path),
        },
    }
    twin_manifest_path = out / "twin_manifest.json"
    twin_manifest_path.write_text(
        json.dumps(twin_manifest, indent=2, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    return {
        "out_dir": str(out),
        "manifest": twin_manifest,
        "route": route,
        "states": states,
        "paths": {
            **{k: str(v) for k, v in paths.items()},
            "twin_manifest": str(twin_manifest_path),
            "route_json": str(route_json_path),
            "route_geojson": str(route_geojson_path),
            "twin_state_parquet": str(state_parquet),
            "twin_state_csv": str(state_csv),
            "route_plate": str(plate_path),
            "transient_plate": str(transient_path),
        },
    }


def summary_text(result: dict[str, Any]) -> str:
    tm = result["manifest"]
    route = tm["route"]
    lines = [
        f"NORA OSM twin slice · {tm['place']}",
        f"  source: {tm.get('geometry_source')} · snapshot {tm['source_timestamp_osm_base']} · {tm['data_level']}",
        f"  graph: {tm['graph_stats']['edges']} edges · {tm['graph_stats']['nodes']} nodes · sha256 {str(tm['graph_hash'])[:16]}…",
        f"  route: {route['from']['label']} -> {route['to']['label']} · {route['distance_km']} km "
        f"({route['road_km']} road + {route['ferry_km']} ferry)",
        f"  time: {route['drive_min']} min drive + {route['ferry_wait_min']} min wait + {route['ferry_min']} min ferry "
        f"= {route['total_min']} min scenario estimate",
        f"  wait: {route.get('wait_policy')}",
        f"  states: {tm['transient']['rows']} rows at {tm['transient']['dt_s']:.0f} s · phases {', '.join(tm['transient']['phases'])}",
        f"  plates: {result['paths']['route_plate']} · {result['paths']['transient_plate']}",
        f"  manifest: {result['paths']['twin_manifest']}",
        f"  licence: {tm['licence']} · {tm['attribution']}",
        f"  boundary: scenario estimate on real OSM geometry, not a measured trip",
    ]
    return "\n".join(lines)
