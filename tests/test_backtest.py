"""Decision eval loop: last-winter backtests and the CI eval gate."""
import json
import os

os.environ["NBD_OFFLINE"] = "1"


def test_backtest_gate_passes_and_publishes_report(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    from evals.backtest import run_gate

    result = run_gate(write=True)
    assert result["passed"], result["errors"]
    assert result["workflows"] == 10
    assert result["data_source"] == "synthetic"
    report = tmp_path / "evals" / "backtest.json"
    assert report.is_file()
    assert (tmp_path / "evals" / "backtest.md").is_file()
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert len(payload["workflows"]) == 10
    for name, rec in payload["workflows"].items():
        assert rec["data_source"] == "synthetic"
        assert "synthetic" in rec["data_note"].lower()
        assert rec["window"]["start"] == "2025-12-01"
        assert rec["regret"] >= 0
        assert rec["calibration"]["metric"]
        assert rec["calibration"]["passed"], (name, rec["calibration"])
        if name == "vegvesen_winter":
            assert rec["scenario"]["shift_km"] == 340.0
            assert rec["status"] == "evaluated"
            adversary = rec["legacy_scenario"]
            assert adversary["scenario"]["shift_km"] == 260.0
            assert adversary["status"] == "abstain"
            assert adversary["chosen_value"] is None and adversary["regret"] is None
            assert adversary["calibration"]["passed"] is False
    assert "Winter legacy scenario (260 km shift): abstain" in (tmp_path / "evals" / "backtest.md").read_text()


def test_eval_gate_refuses_regression_and_missing_workflow():
    from evals.backtest import check_records

    gold = {"workflows": {"a": {"max_regret": 1.0, "calibration_min": 0.5, "calibration_max": 1.5}}}
    good = {
        "workflow": "a", "method": "x", "data_source": "synthetic",
        "data_note": "synthetic method check", "chosen_value": 1.0, "regret": 0.5,
        "calibration": {"metric": "m", "value": 1.0, "passed": True, "detail": ""},
    }
    assert check_records([good], gold) == []
    bad = dict(good, regret=2.0)
    errors = check_records([bad], gold)
    assert any("exceeds gate" in e for e in errors)
    missing = check_records([], gold)
    assert any("missing workflows" in e for e in missing)
    failed_cal = dict(good, calibration={**good["calibration"], "value": 0.1, "passed": False})
    errors = check_records([failed_cal], gold)
    assert any("outside gate" in e for e in errors)
    assert any("calibration marked failed" in e for e in errors)
