"""Decision loop: store a gated choice, record the real outcome and measured regret."""
import json
import os

os.environ["NBD_OFFLINE"] = "1"

import pytest

from nbd import decisions, system


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))


def test_record_decision_and_plan_regret(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    run = system.run_workflow("fusen")
    assert run["all_passed"], run["refused"]

    d = decisions.record_decision(run["run_id"], "Install 400 kWh battery", "Kari", "2027-03-01")
    assert d["status"] == "open"
    assert d["run_id"] == run["run_id"]
    assert d["owner"] == "Kari" and d["review_date"] == "2027-03-01"
    assert d["expected_kpi"] == "saving_nok_per_year_est"
    assert d["expected_value"] == pytest.approx(
        next(k["value"] for k in run["kpis"] if k["key"] == "saving_nok_per_year_est"))
    assert decisions.get_decision(d["decision_id"])["choice"] == "Install 400 kWh battery"
    assert len(decisions.list_decisions("open")) == 1

    observed = d["expected_value"] * 0.8
    closed = decisions.record_outcome(d["decision_id"], observed, note="metered year")
    assert closed["status"] == "reviewed"
    out = closed["outcome"]
    assert out["regret_kind"] == "plan_forecast"
    assert out["measured_regret"] == pytest.approx(d["expected_value"] - observed)
    assert decisions.list_decisions("open") == []
    with pytest.raises(ValueError, match="already reviewed"):
        decisions.record_outcome(d["decision_id"], observed)

    ledger = json.loads((tmp_path / "out" / "decisions" / "ledger.json").read_text(encoding="utf-8"))
    assert ledger["decisions"][0]["decision_id"] == d["decision_id"]


def test_counterfactual_regret_for_min_direction(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    run = system.run_workflow("grieg")
    assert run["all_passed"], run["refused"]
    d = decisions.record_decision(run["run_id"], "Slow steam across legs", "Ola", "2027-04-01")
    assert d["direction"] == "min"
    closed = decisions.record_outcome(d["decision_id"], 190.0, counterfactual_value=180.0)
    out = closed["outcome"]
    assert out["regret_kind"] == "counterfactual"
    assert out["measured_regret"] == pytest.approx(10.0)
    assert out["error_vs_expected"] == pytest.approx(190.0 - d["expected_value"])


def test_decision_refuses_bad_inputs_and_refused_runs(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    run = system.run_workflow("fusen")

    with pytest.raises(ValueError, match="not found"):
        decisions.record_decision("no-such-run", "choice", "owner", "2027-03-01")
    with pytest.raises(ValueError, match="ISO date"):
        decisions.record_decision(run["run_id"], "choice", "owner", "March 2027")
    with pytest.raises(ValueError, match="choice is required"):
        decisions.record_decision(run["run_id"], " ", "owner", "2027-03-01")
    with pytest.raises(ValueError, match="owner is required"):
        decisions.record_decision(run["run_id"], "choice", " ", "2027-03-01")
    with pytest.raises(ValueError, match="KPI"):
        decisions.record_decision(run["run_id"], "choice", "owner", "2027-03-01", kpi="not_a_kpi")

    refused_dir = tmp_path / "out" / "system" / "fusen-refused"
    refused_dir.mkdir(parents=True)
    (refused_dir / "workflow.json").write_text(json.dumps({
        "run_id": "fusen-refused", "demo": "fusen", "company": "FUSen", "all_passed": False,
        "refused": "G4_provenance failed", "kpis": [], "checks": [],
    }), encoding="utf-8")
    with pytest.raises(ValueError, match="refused by gates"):
        decisions.record_decision("fusen-refused", "choice", "owner", "2027-03-01")
    with pytest.raises(ValueError, match="not found"):
        decisions.record_outcome("dec-missing", 1.0)
