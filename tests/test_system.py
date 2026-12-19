"""System wiring: catalog, gated workflow artifacts and the HTTP control plane."""
import json
import os
import threading
from urllib.request import Request, urlopen

import pytest

os.environ["NBD_OFFLINE"] = "1"

from nbd import system, web
from nbd.report import GATES


def test_catalog_connects_all_layers_and_tools():
    snap = system.snapshot()
    assert [layer["id"] for layer in snap["layers"]] == ["L0", "L1", "L2", "L3", "L4", "L5", "L6"]
    assert snap["health"]["tools_total"] == len(snap["tools"])
    assert snap["health"]["tools_ready"] >= 44
    assert snap["health"]["workflows"] == len(snap["demos"]) == 10
    assert snap["health"]["mcp_tools"] == system.MCP_TOOL_COUNT == 37
    ids = {tool["id"] for tool in snap["tools"]}
    for needed in ("get_spot_prices", "battery_dispatch", "solve_cvrp", "gates_report", "solve_glitre", "nbd-mcp", "nbd-web"):
        assert needed in ids
    assert all(layer["tool_count"] > 0 for layer in snap["layers"])
    assert len(snap["sources"]) == 9
    assert all(source["probe"] for source in snap["sources"])


def test_workflow_writes_report_brief_and_card(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    run = system.run_workflow("fusen")
    assert run["all_passed"], run["refused"]
    assert len(run["checks"]) == 7
    assert all(check["passed"] for check in run["checks"])
    assert run["surface"]["distinct_outcomes"] >= 2
    assert run["data_level"] == "synthetic"
    assert run["data_inputs"] and all(i["level"] == "synthetic" for i in run["data_inputs"])

    run_dir = tmp_path / "system" / run["run_id"]
    for name in ("result.json", "result.csv", "card.json", "report.json", "brief.html", "workflow.json"):
        assert (run_dir / name).is_file(), name

    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert report["run_id"] == run["run_id"]
    assert set(report["gates"]) == set(GATES)
    assert all(gate["passed"] for gate in report["gates"].values())
    assert report["entries"]["peak_after_kw"]["source"].startswith("pv:synthetic")
    assert report["data_inputs"] == run["data_inputs"]

    brief = (run_dir / "brief.html").read_text(encoding="utf-8")
    assert "http" not in brief.replace("http-equiv", "")
    assert "FUSen" in brief and "synthetic" in brief
    assert "Data inputs" in brief and "Building load" in brief and ">synthetic</span>" in brief

    assert system.load_run(run["run_id"])["demo"] == "fusen"
    assert system.list_runs()[0]["run_id"] == run["run_id"]


def test_mcp_run_tools_return_cited_numbers(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    from nbd import mcp_server

    run = json.loads(mcp_server.run_workflow("fusen"))
    assert run["run_id"].startswith("fusen-")
    assert run["all_passed"], run["refused"]
    assert run["provenance"]["data_level"] == "synthetic"
    assert run["provenance"]["data_inputs"]
    assert run["kpis"] and all(k["run_id"] == run["run_id"] for k in run["kpis"])
    assert all(run["run_id"] in k["source"] for k in run["kpis"])

    listed = json.loads(mcp_server.list_runs(5))
    assert listed["count"] >= 1
    first = listed["runs"][0]
    assert first["run_id"] == run["run_id"]
    assert first["provenance"]["data_source"] == run["provenance"]["data_source"]

    got = json.loads(mcp_server.get_run(run["run_id"]))
    assert got["run_id"] == run["run_id"]
    assert got["kpis"] == run["kpis"]

    row = run["kpis"][0]
    explained = json.loads(mcp_server.explain_kpi(run["run_id"], row["key"]))
    assert explained["run_id"] == run["run_id"]
    assert explained["value"] == row["value"] and explained["unit"] == row["unit"]
    assert run["run_id"] in explained["source"]
    assert explained["provenance"]["data_inputs"]

    second = json.loads(mcp_server.run_workflow("fusen", {"cap_kwh": 800.0}))
    assert second["all_passed"], second["refused"]
    compared = json.loads(mcp_server.compare_runs(run["run_id"], second["run_id"]))
    assert compared["comparable"]
    assert compared["run_ids"] == [run["run_id"], second["run_id"]]
    assert compared["provenance"]["a"]["data_inputs"]
    assert compared["changes"]
    assert all(c["run_id_a"] == run["run_id"] and c["run_id_b"] == second["run_id"]
               for c in compared["changes"])

    import asyncio
    names = {tool.name for tool in asyncio.run(mcp_server.mcp.list_tools())}
    assert len(names) == system.MCP_TOOL_COUNT == 37
    assert {"discover_capabilities", "capability_health", "fetch_met_forecast", "fetch_nvdb_road_objects", "search_crossref_publications", "verify_scientific_run"} <= names
    assert {"run_workflow", "get_run", "list_runs", "compare_runs", "explain_kpi"} <= names


def test_mcp_run_tools_refuse_uncited_numbers(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    from nbd import mcp_server

    missing = json.loads(mcp_server.get_run("no-such-run"))
    assert missing["error"] == "run not found" and "kpis" not in missing

    missing_kpi = json.loads(mcp_server.explain_kpi("no-such-run", "saving_nok_window"))
    assert missing_kpi["error"] == "run not found" and "value" not in missing_kpi

    bad = json.loads(mcp_server.run_workflow("does-not-exist"))
    assert bad["run_id"] is None and "error" in bad and "kpis" not in bad

    refused_dir = tmp_path / "system" / "fusen-refused"
    refused_dir.mkdir(parents=True)
    (refused_dir / "workflow.json").write_text(json.dumps({
        "run_id": "fusen-refused", "demo": "fusen", "all_passed": False,
        "refused": "G4_provenance failed", "data_level": "synthetic",
        "data_source": "pv:synthetic", "data_inputs": [],
        "kpis": [{"key": "saving_nok_window", "value": 123.0, "unit": "NOK",
                  "source": "run fusen-refused"}],
        "checks": [{"id": "G4_provenance", "passed": False, "detail": "no source"}],
    }), encoding="utf-8")
    refused = json.loads(mcp_server.get_run("fusen-refused"))
    assert refused["all_passed"] is False and refused["kpis"] == []
    explained = json.loads(mcp_server.explain_kpi("fusen-refused", "saving_nok_window"))
    assert explained["error"].startswith("run refused") and "value" not in explained
    compared = json.loads(mcp_server.compare_runs("fusen-refused", "fusen-refused"))
    assert compared["comparable"] is False and "changes" not in compared


def test_workflow_rejects_unknown_demo():
    with pytest.raises(ValueError, match="unknown workflow"):
        system.run_workflow("does-not-exist")


def test_web_control_plane_serves_api_and_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    server = web.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base + "/api/system", timeout=10) as resp:
            snap = json.loads(resp.read().decode("utf-8"))
        assert snap["health"]["layers"] == 7
        assert snap["health"]["tools_total"] >= 40

        with urlopen(base + "/", timeout=10) as resp:
            page = resp.read().decode("utf-8")
        assert "NORA Decision System" in page and "app.js" in page

        req = Request(base + "/api/run", data=json.dumps({"demo": "grieg"}).encode("utf-8"),
                      headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(req, timeout=30) as resp:
            outcome = json.loads(resp.read().decode("utf-8"))
        run = outcome["latest"]
        assert run["all_passed"], run["refused"]

        with urlopen(base + run["artifacts"]["brief_html"], timeout=10) as resp:
            brief = resp.read().decode("utf-8")
        assert "Grieg" in brief

        with urlopen(base + "/architecture", timeout=10) as resp:
            assert resp.status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
