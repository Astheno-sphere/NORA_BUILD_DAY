"""Cross-boundary tests: a green demo is not a validated decision."""
import json
from urllib.error import HTTPError
from urllib.request import urlopen
import threading

import pytest

from nbd import system, web


def test_packet_detects_changed_artifact_and_summary(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OFFLINE", "1")
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    run = system.run_workflow("fusen", {"days": 4})
    assert run["all_passed"], run["refused"]
    assert run["claim_scope"] == "method_demo_only"
    assert run["operational_approved"] is False
    directory = tmp_path / "system" / run["run_id"]
    loaded = system.load_run(run["run_id"])
    assert loaded["science_integrity"]["integrity_passed"]
    assert loaded["science_integrity"]["review_eligible"] is False
    assert loaded["science"]["blocked_checks"]
    assert loaded["parameters"]["days"] == 4
    record = directory / "workflow.json"
    original = record.read_text()
    forged = json.loads(original)
    forged["kpis"][0]["value"] += 100
    record.write_text(json.dumps(forged))
    refused = system.load_run(run["run_id"])
    assert not refused["all_passed"] and not refused["kpis"]
    for mutated in ("data_level", "surface", "science", "science_status", "artifacts"):
        forged = json.loads(original)
        if mutated == "science":
            del forged["science"]
        elif mutated == "science_status":
            forged["science"]["review_eligible"] = True
            forged["science"]["blocked_checks"] = []
        elif mutated == "artifacts":
            forged["artifacts"]["forged"] = "/artifacts/forged.csv"
        else:
            forged[mutated] = "forged"
        record.write_text(json.dumps(forged))
        refused = system.load_run(run["run_id"])
        assert not refused["all_passed"] and not refused["kpis"], mutated
        assert not system.list_runs(1)[0]["all_passed"]
        assert refused["data_level"] == "unverified"
    record.write_text(original)
    (directory / "result.csv").write_text("modified")
    refused = system.load_run(run["run_id"])
    assert not refused["all_passed"] and not refused["kpis"]
    assert "artifact:result.csv" in refused["science_integrity"]["failed_checks"]


def test_refusal_never_writes_candidate_artifacts(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OFFLINE", "1")
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    run = system.run_workflow("fusen", with_surface=False)
    assert not run["all_passed"]
    assert not run["kpis"] and run["surface"] is None
    directory = tmp_path / "system" / run["run_id"]
    assert {p.name for p in directory.iterdir()} == {"workflow.json"}
    # A legacy refused run may already have leaked files on disk. HTTP must not serve them.
    (directory / "result.csv").write_text("rejected,123")
    server = web.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}"
        with pytest.raises(HTTPError) as error:
            urlopen(base + f"/artifacts/{run['run_id']}/result.csv", timeout=5)
        assert error.value.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


def test_surface_uses_actual_non_swept_parameters(monkeypatch):
    from types import SimpleNamespace
    seen = []
    def stub(**params):
        seen.append(params)
        return SimpleNamespace(kpis={"saving_nok_per_year_est": params["cap_kwh"]})
    monkeypatch.setitem(system.SOLUTIONS, "fusen", stub)
    system._build_surface("fusen", {"days": 4, "kwp": 99})
    assert all(p["days"] == 4 and p["kwp"] == 99 for p in seen)
    assert [p["cap_kwh"] for p in seen] == [200.0, 400.0, 800.0]


def test_plain_source_url_is_not_external_asset():
    assert not system._has_external_assets("<p>Source: https://example.org</p>")
    assert system._has_external_assets('<img src="https://example.org/image.png">')
