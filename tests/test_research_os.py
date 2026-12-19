"""Offline checks for the research OS control plane: archive, claims, workers, jobs, RAVEN and mutation auth."""
from __future__ import annotations

import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from nbd import cli, system, web
from nbd.control import (EventLog, JobLimitError, JobRunner, JobStore, Stage,
                         get_worker, list_workers, load_workers)
from nbd.raven import QUESTIONS, review_run
from nbd.science import Evidence, ExperimentManifest
from nbd.science.archive import (ArchiveError, Claim, EvidenceArchive, EvidenceTier,
                                 assess_claim)


# ----------------------------------------------------------------- archive
def test_archive_put_get_verify_and_json(tmp_path):
    archive = EvidenceArchive(tmp_path / "archive")
    entry = archive.put(b"raw observation bytes", media_type="text/csv", source="fixture")
    assert len(entry["digest"]) == 64 and entry["size_bytes"] == len(b"raw observation bytes")
    assert archive.get(entry["digest"]) == b"raw observation bytes"
    assert archive.verify(entry["digest"])
    again = archive.put(b"raw observation bytes", source="fixture")
    assert again["stored_at"] == entry["stored_at"]
    json_entry = archive.put_json({"b": 1, "a": 2})
    assert archive.get(json_entry["digest"]) == b'{"a":2,"b":1}'
    assert json_entry["media_type"] == "application/json"
    entries = archive.entries()
    assert {item["digest"] for item in entries} == {entry["digest"], json_entry["digest"]}
    assert (tmp_path / "archive" / "sha256" / entry["digest"][:2] / entry["digest"]).is_file()
    with pytest.raises(TypeError):
        archive.put("not bytes")
    with pytest.raises(ValueError):
        archive.put(b"x", media_type="")
    with pytest.raises(ValueError):
        archive.get("../escape")
    with pytest.raises(ArchiveError):
        archive.get("0" * 64)


def test_archive_detects_tampered_blob(tmp_path):
    archive = EvidenceArchive(tmp_path / "archive")
    entry = archive.put(b"original")
    blob = tmp_path / "archive" / "sha256" / entry["digest"][:2] / entry["digest"]
    blob.write_bytes(b"tampered")
    assert not archive.verify(entry["digest"])
    with pytest.raises(ArchiveError):
        archive.get(entry["digest"])
    with pytest.raises(ArchiveError):
        archive.put(b"original")


# ----------------------------------------------------------------- evidence tiers and claims
def _manifest(kind="observed", source="field", second=None):
    items = [Evidence.from_bytes("obs", source, kind, b"payload", "v1")]
    if second:
        items.append(Evidence.from_bytes("obs2", second, "observed", b"payload2", "v1"))
    return ExperimentManifest(operation="reference.test", model_version="1.0",
                              code_revision="a" * 40, seed=1, parameters={},
                              environment={"python": "3.12.0"}, evidence=tuple(items))


def test_claim_tier_cannot_exceed_supported_evidence():
    synthetic = _manifest("synthetic", "fixture")
    assert [item.name for item in EvidenceTier] == ["E0", "E1", "E2", "E3", "E4", "E5"]
    assert EvidenceTier.E1.description
    supported = assess_claim(Claim("c1", "Method estimate.", EvidenceTier.E1, ("obs",)), synthetic)
    assert supported["status"] == "supported" and supported["claimed_tier"] == "E1"
    over = assess_claim(Claim("c2", "Field saving.", EvidenceTier.E3, ("obs",)), synthetic)
    assert over["status"] == "not_supported"
    assert any("exceeds supported" in issue for issue in over["issues"])
    missing = assess_claim(Claim("c3", "Field saving.", EvidenceTier.E1, ("absent",)), synthetic)
    assert missing["status"] == "not_supported"
    observed = _manifest("observed", "field")
    assert assess_claim(Claim("c4", "Measured value.", EvidenceTier.E3, ("obs",)), observed)["status"] == "supported"
    e4_no_review = assess_claim(Claim("c5", "Verified value.", EvidenceTier.E4, ("obs",)), observed)
    assert e4_no_review["status"] == "not_supported"
    assert any("independent validation" in issue for issue in e4_no_review["issues"])
    digest = "b" * 64
    e4 = assess_claim(Claim("c6", "Verified value.", EvidenceTier.E4, ("obs",),
                            independent_validation=digest), observed)
    assert e4["status"] == "supported" and e4["supported_tier"] == "E4"
    e5_one_source = assess_claim(Claim("c7", "Replicated value.", EvidenceTier.E5, ("obs",),
                                       independent_validation=digest), observed)
    assert e5_one_source["status"] == "not_supported"
    assert any("two distinct sources" in issue for issue in e5_one_source["issues"])
    both = _manifest("observed", "field", second="independent-model")
    e5 = assess_claim(Claim("c8", "Replicated value.", EvidenceTier.E5, ("obs", "obs2"),
                            independent_validation=digest), both)
    assert e5["status"] == "supported" and e5["supported_tier"] == "E5"
    assert Claim.from_dict(Claim("c9", "Round trip.", EvidenceTier.E1, ("obs",)).to_dict()).tier is EvidenceTier.E1
    with pytest.raises(ValueError):
        Claim("bad id!", "x", EvidenceTier.E1, ("obs",))
    with pytest.raises(TypeError):
        Claim("c10", "x", 1, ("obs",))
    with pytest.raises(ValueError):
        Claim("c11", "x", EvidenceTier.E1, ())


# ----------------------------------------------------------------- workers
def test_worker_manifest_catalogue_and_stages(tmp_path):
    workers = load_workers()
    assert len(workers) >= 6
    assert len({worker.id for worker in workers}) == len(workers)
    evidence = get_worker("evidence-connectors")
    assert evidence.stage is Stage.EXPOSED
    assert evidence.capabilities == ("met.locationforecast", "nvdb.road_objects", "crossref.works")
    assert not evidence.as_dict()["production_approved"]
    assert all(item["stage"] == "discovered" for item in list_workers()
               if item["id"] != "evidence-connectors")
    with pytest.raises(ValueError):
        get_worker("no-such-worker")
    bad = tmp_path / "bad.yaml"
    bad.write_text("workers:\n  - id: x\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_workers(bad)
    unknown_cap = tmp_path / "unknown.yaml"
    worker = {"id": "x", "name": "X", "runtime": "python", "isolation": "process",
              "network": "none", "licensed": False, "platform": "any",
              "capabilities": ["no.such.capability"], "timeout_s": 10,
              "max_concurrency": 1, "stage": "discovered", "notes": ""}
    unknown_cap.write_text(json.dumps({"workers": [worker]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_workers(unknown_cap)


# ----------------------------------------------------------------- events and jobs
def test_event_log_append_order_and_tamper(tmp_path):
    log = EventLog(tmp_path / "events.jsonl")
    first = log.append("job.queued", "tester", {"job_id": "j1"})
    second = log.append("job.completed", "runner", {"job_id": "j1"})
    assert first["seq"] == 1 and second["seq"] == 2
    assert [item["kind"] for item in log.tail(1)] == ["job.completed"]
    raw = (tmp_path / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(raw) == 2 and raw[0].startswith('{"actor":"tester"')
    with pytest.raises(ValueError):
        log.append("Bad Kind", "tester")
    with pytest.raises(ValueError):
        log.append("job.queued", "tester", {"blob": "x" * 20000})
    (tmp_path / "events.jsonl").write_text("not json\n", encoding="utf-8")
    with pytest.raises(ValueError):
        log.append("job.queued", "tester")


def test_job_runner_records_workflow_and_probe_jobs(tmp_path):
    calls = []

    def fake_run(demo, params=None):
        calls.append((demo, params))
        return {"run_id": f"{demo}-run", "demo": demo, "all_passed": demo != "refused",
                "refused": None if demo != "refused" else "gate failed", "data_level": "synthetic"}

    runner = JobRunner(out_dir=tmp_path, run_workflow=fake_run,
                       run_probes=lambda: [{"probe": "prices", "status": "ok", "detail": "1 slot", "ms": 5}])
    job = runner.submit_and_execute("workflow_run", {"demo": "fusen", "params": {"days": 4}}, actor="test")
    assert job["status"] == "succeeded" and job["run_id"] == "fusen-run"
    assert job["result"]["runs"][0]["all_passed"] is True
    assert calls == [("fusen", {"days": 4})]
    refused = runner.submit_and_execute("workflow_run", {"demo": "refused"})
    assert refused["status"] == "refused"
    probe = runner.submit_and_execute("probe", {})
    assert probe["status"] == "succeeded"
    assert probe["result"]["results"][0]["probe"] == "prices"
    store = JobStore(tmp_path / "control" / "jobs.json")
    assert len(store.list(10)) == 3
    assert store.list(1)[0]["job_id"] == probe["job_id"]
    events = EventLog(tmp_path / "control" / "events.jsonl").read_all()
    kinds = [event["kind"] for event in events]
    assert kinds.count("job.queued") == 3 and kinds.count("job.completed") == 3
    assert any(event["kind"] == "job.started" for event in events)
    with pytest.raises(KeyError):
        runner.execute("job-20000101-000000-000000")
    with pytest.raises(ValueError):
        runner.execute(job["job_id"])
    with pytest.raises(ValueError):
        runner.submit("bad_kind", {})


def test_job_store_bounds_and_parameter_limits(tmp_path):
    store = JobStore(tmp_path / "jobs.json")
    for index in range(8):
        store.create("probe", {"n": index})
    with pytest.raises(JobLimitError):
        store.create("probe", {})
    with pytest.raises(ValueError):
        JobStore(tmp_path / "other.json").create("probe", {"blob": "x" * 5000})
    assert store.get("../escape") is None
    assert store.get("job-20000101-000000-000000") is None


def test_job_runner_refuses_failed_workflow_without_hiding_error(tmp_path):
    def broken(demo, params=None):
        raise RuntimeError("solver exploded")
    runner = JobRunner(out_dir=tmp_path, run_workflow=broken)
    job = runner.submit_and_execute("workflow_run", {"demo": "fusen"})
    assert job["status"] == "failed" and "solver exploded" in job["error"]
    events = EventLog(tmp_path / "control" / "events.jsonl").read_all()
    assert any(event["kind"] == "job.failed" for event in events)


# ----------------------------------------------------------------- RAVEN
def test_raven_reviews_refused_and_legacy_runs():
    review = review_run(None, run_id="missing")
    assert review["verdict"] == "not_found" and review["findings"] == []
    refused = review_run({"run_id": "r1", "all_passed": False, "claim_scope": "method_demo_only"})
    assert refused["verdict"] == "refused" and refused["operational_approved"] is False
    assert [item["question"] for item in refused["findings"]] == [item[0] for item in QUESTIONS]
    assert refused["findings"][0]["status"] == "fail"


def test_raven_reviews_gated_run_and_detects_bad_integrity():
    record = {
        "run_id": "r2", "all_passed": True, "claim_scope": "method_demo_only",
        "data_source": "x:synthetic", "data_inputs": [
            {"key": "x", "label": "X", "level": "synthetic", "source": "fixture", "rows": 3, "note": ""}],
        "assumptions": ["demonstration only"], "operational_approved": False,
        "surface": {"distinct_outcomes": 3},
        "science_integrity": {"integrity_passed": True, "failed_checks": [], "verification": {"checks": []}},
    }
    review = review_run(record)
    assert review["verdict"] == "requires_independent_review"
    statuses = {item["question"]: item["status"] for item in review["findings"]}
    assert statuses["assumption_justification"] == "unknown"
    assert statuses["robustness"] == "pass"
    assert statuses["independent_reproduction"] == "unknown"
    assert statuses["decision_suitability"] == "unknown"
    broken = dict(record, science_integrity={"integrity_passed": False, "failed_checks": ["artifact:result.csv"]})
    rejected = review_run(broken)
    assert rejected["verdict"] == "rejected"
    assert {item["question"]: item["status"] for item in rejected["findings"]}["implementation_fidelity"] == "fail"
    approved = review_run(dict(record, operational_approved=True))
    assert approved["verdict"] == "rejected"
    assert {item["question"]: item["status"] for item in approved["findings"]}["decision_suitability"] == "fail"


# ----------------------------------------------------------------- workflow archive and web auth
def test_workflow_archives_input_metadata_and_detects_archive_tamper(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OFFLINE", "1")
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    run = system.run_workflow("fusen", {"days": 4})
    assert run["all_passed"], run["refused"]
    packet = json.loads((tmp_path / "system" / run["run_id"] / "science.json").read_text(encoding="utf-8"))
    digest = packet["evidence_archive"]["digest"]
    assert packet["evidence_archive"]["storage"] == "content_addressed"
    archive = EvidenceArchive(tmp_path / "science" / "archive")
    assert archive.verify(digest)
    loaded = system.load_run(run["run_id"])
    assert loaded["all_passed"] and loaded["science_integrity"]["integrity_passed"]
    review = review_run(loaded)
    assert review["verdict"] == "requires_independent_review"
    blob = tmp_path / "science" / "archive" / "sha256" / digest[:2] / digest
    blob.write_bytes(b"tampered")
    refused = system.load_run(run["run_id"])
    assert not refused["all_passed"] and not refused["kpis"]
    assert "evidence_archive_blob" in refused["science_integrity"]["failed_checks"]


def test_remote_bind_requires_control_token_for_mutations(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setattr(system, "run_workflow", lambda demo, params=None: {
        "run_id": "fake-run", "demo": demo, "all_passed": True, "refused": None,
        "data_level": "synthetic", "kpis": [], "checks": []})
    server = web.make_server("0.0.0.0", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with urlopen(base + "/api/health", timeout=10) as response:
            assert response.status == 200
        body = json.dumps({"demo": "fusen"}).encode("utf-8")
        for headers in ({"Content-Type": "application/json"},
                        {"Content-Type": "application/json", "X-NORA-Token": "wrong"}):
            request = Request(base + "/api/run", data=body, headers=headers, method="POST")
            with pytest.raises(HTTPError) as error:
                urlopen(request, timeout=10)
            assert error.value.code == 403
        with urlopen(base + "/api/jobs", timeout=10) as response:
            assert json.loads(response.read())["jobs"] == []
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)

    toggled = web.make_server("0.0.0.0", 0, control_token="secret-token")
    thread = threading.Thread(target=toggled.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{toggled.server_address[1]}"
    try:
        request = Request(base + "/api/run", data=body,
                          headers={"Content-Type": "application/json", "X-NORA-Token": "secret-token"},
                          method="POST")
        with urlopen(request, timeout=10) as response:
            outcome = json.loads(response.read())
        assert outcome["job"]["status"] == "succeeded"
        assert outcome["latest"]["all_passed"] is True
        with urlopen(base + "/api/events", timeout=10) as response:
            events = json.loads(response.read())["events"]
        assert any(event["kind"] == "job.completed" for event in events)
        job_id = outcome["job"]["job_id"]
        with urlopen(base + f"/api/jobs/{job_id}", timeout=10) as response:
            assert json.loads(response.read())["status"] == "succeeded"
    finally:
        toggled.shutdown()
        toggled.server_close()
        thread.join(5)


# ----------------------------------------------------------------- CLI
def test_cli_workers_jobs_and_raven_commands(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("NBD_OFFLINE", "1")
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "cache"))
    assert cli.main(["workers", "--json"]) == 0
    workers = json.loads(capsys.readouterr().out)
    assert {worker["id"] for worker in workers} >= {"evidence-connectors", "geospatial"}
    assert cli.main(["workers", "no-such-worker"]) == 2
    capsys.readouterr()
    run = system.run_workflow("fusen", {"days": 4})
    assert run["all_passed"]
    assert cli.main(["raven", run["run_id"], "--json"]) == 0
    review = json.loads(capsys.readouterr().out)
    assert review["verdict"] == "requires_independent_review"
    assert cli.main(["jobs", "run", "fusen"]) == 0
    job = json.loads(capsys.readouterr().out)
    assert job["status"] == "succeeded"
    assert cli.main(["jobs", "list", "--json"]) == 0
    jobs = json.loads(capsys.readouterr().out)
    assert jobs and jobs[0]["job_id"] == job["job_id"]
    assert cli.main(["jobs", "show", job["job_id"]]) == 0
    assert json.loads(capsys.readouterr().out)["run_id"] == job["run_id"]
