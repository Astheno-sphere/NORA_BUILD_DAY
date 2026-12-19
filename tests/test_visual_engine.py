"""Offline tests for the visual engine: scene contract, exchange, kernel, CLI and API."""
from __future__ import annotations

import base64
import json
import struct
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from nbd import cli, web
from nbd.control import EventLog, JobRunner, JobStore
from nbd.science import Metric
from nbd.science.archive import EvidenceArchive
from nbd.visual import (
    ARTIFACT_FILES, ARTIFACT_NAMES, CHARCOAL, GOLD, OXBLOOD, PAPER,
    LineGeometry, PointGeometry, PolygonGeometry, Scene, SceneLayer, SceneSource,
    VISUAL_MANIFEST_SCHEMA, VisualStore, render_scene_svg, scene_from_osm_output,
    scene_to_geojson, scene_to_gltf, verify_visual_packet,
)

ATTRIBUTION = "© OpenStreetMap contributors"


def _write_osm_slice(root, *, data_level="cache"):
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        "source": "OpenStreetMap via Overpass API",
        "place": "Molde, Møre og Romsdal, Norway",
        "source_timestamp_osm_base": "2026-12-15T15:00:00Z",
        "licence": "ODbL 1.0", "attribution": ATTRIBUTION, "data_level": data_level,
        "graph_hash": "a" * 64, "raw_sha256": "b" * 64, "edges": 3, "nodes": 4,
        "view_bbox_wgs84": [7.0, 62.63, 7.3, 62.8],
    }
    route = {
        "from": {"label": "Molde", "lon": 7.1, "lat": 62.7},
        "to": {"label": "Furneset", "lon": 7.12, "lat": 62.69},
        "distance_m": 1500.0, "road_m": 400.0, "ferry_m": 1100.0,
        "drive_s": 40.0, "ferry_s": 600.0, "ferry_wait_s": 300.0, "total_s": 940.0,
        "speed_factor": 0.85, "wait_policy": "OSM interval / 2",
    }
    geojson = {
        "type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {"role": "route_road", "name": "Main"},
             "geometry": {"type": "LineString", "coordinates": [[7.1, 62.7], [7.11, 62.7], [7.12, 62.7]]}},
            {"type": "Feature", "properties": {"role": "route_ferry", "name": "Test Ferry"},
             "geometry": {"type": "LineString", "coordinates": [[7.12, 62.7], [7.122, 62.695], [7.12, 62.69]]}},
            {"type": "Feature", "properties": {"role": "start", "name": "Molde"},
             "geometry": {"type": "Point", "coordinates": [7.1, 62.7]}},
            {"type": "Feature", "properties": {"role": "end", "name": "Furneset"},
             "geometry": {"type": "Point", "coordinates": [7.12, 62.69]}},
        ],
    }
    water = [{"id": "w60", "name": "Test Lake", "kind": "water",
              "rings": [[[7.102, 62.692], [7.108, 62.692], [7.108, 62.697],
                         [7.102, 62.697], [7.102, 62.692]]]}]
    coastline = [{"id": 70, "name": "", "coords": [[7.115, 62.68], [7.12, 62.685]]}]
    places = [
        {"name": "Molde", "place": "town", "lon": 7.1, "lat": 62.7},
        {"name": "Furneset", "place": "hamlet", "lon": 7.12, "lat": 62.69},
    ]
    twin_manifest = {"assumptions": ["Winter speed factor 0.85 is a scenario input.",
                                     "Not a measured trip and not company evidence."]}
    for name, value in (("manifest.json", manifest), ("route.json", route),
                        ("route.geojson", geojson), ("water.json", water),
                        ("coastline.json", coastline), ("places.json", places),
                        ("twin_manifest.json", twin_manifest)):
        (root / name).write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return root


def _scene(tmp_path, *, data_level="cache", scene_id="demo-route"):
    osm = _write_osm_slice(tmp_path / "osm" / "demo", data_level=data_level)
    return scene_from_osm_output(osm, scene_id=scene_id)


def test_scene_contract_from_osm_output_and_validation(tmp_path):
    scene = _scene(tmp_path)
    assert scene.scene_id == "demo-route"
    assert scene.title == "Molde to Furneset"
    assert scene.source.attribution == ATTRIBUTION
    assert scene.source.licence == "ODbL 1.0"
    assert scene.source.evidence_kind == "derived"
    assert scene.source.graph_sha256 == "a" * 64
    assert scene.operational_approved is False
    styles = {layer.style for layer in scene.layers}
    assert {"water", "coastline", "place", "route-road", "route-ferry",
            "marker-start", "marker-end"} <= styles
    names = {metric.name for metric in scene.metrics}
    assert {"route_distance_km", "route_total_min", "graph_edges", "visual_features"} <= names
    assert scene.to_dict()["operational_approved"] is False
    roundtrip = Scene.from_dict(scene.to_dict())
    assert roundtrip.digest == scene.digest
    assert scene_from_osm_output(tmp_path / "osm" / "demo", scene_id="demo-route").digest == scene.digest
    assert Scene.from_dict(scene.to_dict()).to_dict() == scene.to_dict()

    bad = scene.to_dict()
    bad["operational_approved"] = True
    with pytest.raises(ValueError):
        Scene.from_dict(bad)
    bad = scene.to_dict()
    bad["scene_id"] = "Bad ID"
    with pytest.raises(ValueError):
        Scene.from_dict(bad)
    bad = scene.to_dict()
    bad["schema"] = "wrong"
    with pytest.raises(ValueError):
        Scene.from_dict(bad)
    with pytest.raises(ValueError):
        Scene("x", "t", "", (7.0, 62.0, 6.0, 63.0), scene.source, "scenario_estimate",
              scene.layers, scene.metrics)
    with pytest.raises(TypeError):
        SceneLayer("l", "r", "line", "route-road", (PointGeometry("p", 7.0, 62.0),))

    synthetic = _scene(tmp_path / "synth", data_level="synthetic", scene_id="synth-route")
    assert synthetic.source.evidence_kind == "synthetic"


def test_svg_and_exchange_are_deterministic_and_labelled(tmp_path):
    scene = _scene(tmp_path)
    svg = render_scene_svg(scene)
    assert svg == render_scene_svg(scene)
    assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>')
    assert "<script" not in svg.lower()
    assert "href=" not in svg.lower()
    assert OXBLOOD in svg and GOLD in svg and PAPER in svg and CHARCOAL in svg
    assert ATTRIBUTION in svg and "ODbL 1.0" in svg
    assert "Molde to Furneset" in svg
    assert "scenario_estimate" in svg
    assert "Not operationally approved" in svg
    assert scene.digest[:24] in svg

    geojson = scene_to_geojson(scene)
    assert geojson["type"] == "FeatureCollection"
    assert geojson["metadata"]["scene_sha256"] == scene.digest
    assert geojson["metadata"]["operational_approved"] is False
    roles = {feature["properties"]["role"] for feature in geojson["features"]}
    assert {"route_road", "route_ferry", "start", "end", "water", "coastline", "places"} <= roles
    assert all(feature["properties"]["operational_approved"] is False
               for feature in geojson["features"])

    gltf = scene_to_gltf(scene)
    assert gltf == scene_to_gltf(scene)
    assert gltf["asset"]["version"] == "2.0"
    assert gltf["extras"]["operational_approved"] is False
    assert gltf["extras"]["scene_sha256"] == scene.digest
    assert "Z=0" in gltf["extras"]["height_note"]
    assert "images" not in gltf
    buffer = gltf["buffers"][0]
    assert gltf["buffers"][0]["uri"].startswith("data:application/octet-stream;base64,")
    raw = base64.b64decode(buffer["uri"].split(",", 1)[1])
    assert len(raw) == buffer["byteLength"]
    assert len(gltf["meshes"][0]["primitives"]) == len(gltf["accessors"])
    for view in gltf["bufferViews"]:
        assert view["byteOffset"] % 4 == 0
        assert view["byteOffset"] + view["byteLength"] <= len(raw)
    for accessor in gltf["accessors"]:
        assert accessor["componentType"] == 5126 and accessor["type"] == "VEC3"
        assert accessor["count"] >= 1
        view = gltf["bufferViews"][accessor["bufferView"]]
        assert accessor["count"] * 12 == view["byteLength"]
        first = struct.unpack_from("<3f", raw, view["byteOffset"])
        assert all(value >= accessor["min"][index] - 1e-5 for index, value in enumerate(first))
        assert all(value <= accessor["max"][index] + 1e-5 for index, value in enumerate(first))
    assert {primitive["mode"] for primitive in gltf["meshes"][0]["primitives"]} <= {0, 1, 2}
    assert {"route-road", "route-ferry", "water"} <= {material["name"] for material in gltf["materials"]}


def test_visual_store_binds_kernel_archive_and_detects_tamper(tmp_path):
    scene = _scene(tmp_path)
    store = VisualStore(tmp_path)
    manifest = store.render(scene)
    directory = tmp_path / "visual" / "demo-route"
    for filename, _ in ARTIFACT_FILES.values():
        assert (directory / filename).is_file(), filename
    assert (directory / "visual_manifest.json").is_file()
    assert manifest["schema"] == VISUAL_MANIFEST_SCHEMA
    assert manifest["review_eligible"] is False
    assert manifest["operational_approved"] is False
    assert "scene_replay" in manifest["blocked_checks"]
    assert manifest["claim_assessment"]["status"] == "supported"
    assert manifest["claim_assessment"]["claimed_tier"] == "E2"
    assert manifest["claim_assessment"]["supported_tier"] == "E2"
    archive = EvidenceArchive(tmp_path / "science" / "archive")
    assert archive.verify(manifest["archive"]["digest"])
    assert archive.get(manifest["archive"]["digest"]) == (directory / "scene.json").read_bytes()
    integrity = store.verify("demo-route")
    assert integrity["integrity_passed"] and integrity["failed_checks"] == []
    assert integrity["operational_approved"] is False and integrity["review_eligible"] is False
    assert store.read_artifact("demo-route", "plate.svg") == directory / "plate.svg"
    assert store.read_artifact("demo-route", "visual_manifest.json") is None
    assert [item["scene_id"] for item in store.list_scenes()] == ["demo-route"]
    assert verify_visual_packet(directory)["integrity_passed"]

    replay = VisualStore(tmp_path / "replay")
    replay.render(scene)
    for filename in (*[name for name, _ in ARTIFACT_FILES.values()], "visual_manifest.json"):
        assert (directory / filename).read_bytes() == (tmp_path / "replay" / "visual" / "demo-route" / filename).read_bytes(), filename
    # No operational approval can enter the stored manifest.
    packet = json.loads((directory / "visual_manifest.json").read_text(encoding="utf-8"))
    packet["operational_approved"] = True
    (directory / "visual_manifest.json").write_text(json.dumps(packet), encoding="utf-8")
    assert "operational_approval" in store.verify("demo-route")["failed_checks"]
    (directory / "visual_manifest.json").write_text(
        json.dumps(json.loads((tmp_path / "replay" / "visual" / "demo-route" / "visual_manifest.json").read_text(encoding="utf-8"))),
        encoding="utf-8",
    )

    plate = directory / "plate.svg"
    original = plate.read_bytes()
    plate.write_bytes(original + b"tampered")
    integrity = store.verify("demo-route")
    assert not integrity["integrity_passed"]
    assert "artifact:plate.svg" in integrity["failed_checks"]
    assert store.read_artifact("demo-route", "plate.svg") is None
    plate.write_bytes(original)

    digest = manifest["archive"]["digest"]
    blob = tmp_path / "science" / "archive" / "sha256" / digest[:2] / digest
    blob.write_bytes(b"tampered archive")
    integrity = store.verify("demo-route")
    assert not integrity["integrity_passed"]
    assert "evidence_archive_blob" in integrity["failed_checks"]
    assert store.verify("missing-scene")["failed_checks"] == ["scene_not_found"]


def test_synthetic_scene_claim_is_capped_at_e1(tmp_path):
    scene = _scene(tmp_path, data_level="synthetic", scene_id="synth-route")
    manifest = VisualStore(tmp_path).render(scene)
    assert manifest["evidence_kind"] == "synthetic"
    assert manifest["evidence_tier"] == "E1"
    assert manifest["claim_assessment"]["status"] == "supported"
    assert manifest["claim_assessment"]["supported_tier"] == "E1"
    assert manifest["review_eligible"] is False


def test_cli_visual_render_list_and_verify(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    osm = _write_osm_slice(tmp_path / "osm" / "demo")
    assert cli.main(["visual", "render", "--osm", str(osm), "--scene-id", "demo-route", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["manifest"]["scene_id"] == "demo-route"
    assert payload["integrity"]["integrity_passed"] is True
    assert cli.main(["visual", "list", "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[0]["scene_id"] == "demo-route" and listed[0]["operational_approved"] is False
    assert cli.main(["visual", "verify", "demo-route", "--json"]) == 0
    checked = json.loads(capsys.readouterr().out)
    assert checked["integrity_passed"] is True and checked["evidence_tier"] == "E2"
    assert cli.main(["visual", "verify", "absent-scene"]) == 1
    capsys.readouterr()
    assert cli.main(["visual", "render", "--osm", str(tmp_path / "missing")]) == 2
    capsys.readouterr()


def test_visual_api_render_list_artifacts_and_integrity_gate(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    _write_osm_slice(tmp_path / "osm" / "demo")
    server = web.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base + "/api/visual/scenes", timeout=10) as response:
            assert json.loads(response.read())["scenes"] == []
        body = json.dumps({"slice": "demo", "scene_id": "demo-route"}).encode("utf-8")
        request = Request(base + "/api/visual/render", data=body,
                          headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=20) as response:
            outcome = json.loads(response.read())
        assert outcome["job"]["status"] == "succeeded"
        assert outcome["job"]["kind"] == "visual_render"
        assert outcome["job"]["run_id"] == "demo-route"
        assert outcome["scene"]["evidence_tier"] == "E2"
        assert outcome["scene"]["operational_approved"] is False
        assert outcome["integrity"]["integrity_passed"] is True

        with urlopen(base + "/api/visual/scenes", timeout=10) as response:
            listed = json.loads(response.read())
        assert listed["operational_approved"] is False
        assert [scene["scene_id"] for scene in listed["scenes"]] == ["demo-route"]
        with urlopen(base + "/api/visual/scenes/demo-route", timeout=10) as response:
            stored = json.loads(response.read())
        assert stored["scene_sha256"] == outcome["scene"]["scene_sha256"]
        with urlopen(base + "/api/visual/scenes/demo-route/plate.svg", timeout=10) as response:
            plate = response.read().decode("utf-8")
            assert response.headers.get_content_type() == "image/svg+xml"
        assert OXBLOOD in plate and GOLD in plate and ATTRIBUTION in plate
        with urlopen(base + "/api/visual/scenes/demo-route/scene.gltf", timeout=10) as response:
            gltf = json.loads(response.read())
        assert gltf["asset"]["version"] == "2.0"
        with urlopen(base + "/api/visual/scenes/demo-route/scene.geojson", timeout=10) as response:
            assert json.loads(response.read())["type"] == "FeatureCollection"
        with urlopen(base + "/api/jobs", timeout=10) as response:
            jobs = json.loads(response.read())["jobs"]
        assert jobs[0]["job_id"] == outcome["job"]["job_id"]
        with urlopen(base + "/api/events", timeout=10) as response:
            events = json.loads(response.read())["events"]
        assert any(event["kind"] == "job.completed" and event["payload"].get("run_id") == "demo-route"
                   for event in events)

        for payload, expected in (({"slice": "../escape"}, 400), ({"slice": "absent"}, 404),
                                  ({"slice": "demo", "scene_id": "Bad ID"}, 400)):
            request = Request(base + "/api/visual/render", data=json.dumps(payload).encode("utf-8"),
                              headers={"Content-Type": "application/json"}, method="POST")
            with pytest.raises(HTTPError) as error:
                urlopen(request, timeout=10)
            assert error.value.code == expected
        with pytest.raises(HTTPError) as error:
            urlopen(base + "/api/visual/scenes/demo-route/visual_manifest.json", timeout=10)
        assert error.value.code == 404

        plate_path = tmp_path / "visual" / "demo-route" / "plate.svg"
        plate_path.write_text("tampered", encoding="utf-8")
        with pytest.raises(HTTPError) as error:
            urlopen(base + "/api/visual/scenes/demo-route/plate.svg", timeout=10)
        assert error.value.code == 404
        with urlopen(base + "/api/visual/scenes/demo-route", timeout=10) as response:
            assert response.status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def test_visual_job_kind_is_bounded_and_records_events(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    _write_osm_slice(tmp_path / "osm" / "demo")
    assert JobStore(tmp_path / "jobstore.json").create("visual_render", {"slice": "demo"})["kind"] == "visual_render"
    store = JobStore(tmp_path / "jobstore.json")
    with pytest.raises(ValueError):
        store.create("shell", {})
    runner = JobRunner(out_dir=tmp_path)
    job = runner.submit_and_execute("visual_render", {"slice": "demo", "scene_id": "job-route"})
    assert job["status"] == "succeeded" and job["run_id"] == "job-route"
    assert job["result"]["integrity"]["integrity_passed"] is True
    kinds = [event["kind"] for event in EventLog(tmp_path / "control" / "events.jsonl").read_all()]
    assert kinds == ["job.queued", "job.started", "job.completed"]
    bad = runner.submit_and_execute("visual_render", {"slice": "absent"})
    assert bad["status"] == "failed" and "OSM slice" in bad["error"]
    refused = runner.submit_and_execute("visual_render", {"slice": "../escape"})
    assert refused["status"] == "failed" and "slice name" in refused["error"]
