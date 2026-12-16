"""FUSen installation waste, movement metrics and research-grade checks."""
import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np
import pandas as pd
import pytest

from nbd import system
from nbd.connectors import synthetic as syn
from nbd.engines.motion import (MOVEMENT_CODES, codebook, cohen_kappa, icc_2_1,
                               motion_metrics, reliability, sensor_agreement)
from nbd.solutions import fusen_install


def _toy_sample():
    return pd.DataFrame([
        {"cycle_id": "c1", "seq": 1, "code": "assemble", "duration_s": 10.0,
         "load_kg": 12.0, "posture_score": 1, "hand_travel_m": 0.0},
        {"cycle_id": "c1", "seq": 2, "code": "reach", "duration_s": 5.0,
         "load_kg": 0.0, "posture_score": 2, "hand_travel_m": 0.5},
        {"cycle_id": "c1", "seq": 3, "code": "wait", "duration_s": 5.0,
         "load_kg": 0.0, "posture_score": 3, "hand_travel_m": 0.0},
        {"cycle_id": "c2", "seq": 1, "code": "inspect", "duration_s": 10.0,
         "load_kg": 0.0, "posture_score": 1, "hand_travel_m": 0.0},
        {"cycle_id": "c2", "seq": 2, "code": "move", "duration_s": 10.0,
         "load_kg": 8.0, "posture_score": 3, "hand_travel_m": 1.5},
    ])


def test_codebook_has_all_codes_and_categories():
    book = codebook()
    assert len(book) == len(MOVEMENT_CODES) == 11
    assert set(book["category"]) == {"value_added", "necessary", "waste"}
    assert set(book["code"]) == set(MOVEMENT_CODES)
    assert set(syn.install_motion_ratings(4)["code"]).issubset(MOVEMENT_CODES)


def test_motion_metrics_are_cycle_level_and_add_up():
    m = motion_metrics(_toy_sample())
    assert m["cycles"] == 2
    assert m["movements_per_cycle"] == 2.5
    assert m["value_added_share"] == pytest.approx(10 / 40)
    assert m["necessary_share"] == pytest.approx(10 / 40)
    assert m["motion_waste_share"] == pytest.approx(20 / 40)
    assert m["awkward_share"] == pytest.approx(15 / 40)
    # cycle 1: 12 kg x 1.0; cycle 2: 8 kg x 2.5 -> total 32 / 2 cycles
    assert m["handling_dose_per_panel"] == pytest.approx(16.0)
    assert m["hand_travel_m_per_panel"] == pytest.approx(1.0)


def test_motion_metrics_reject_unknown_code():
    bad = _toy_sample()
    bad.loc[0, "code"] = "dance"
    with pytest.raises(ValueError, match="unknown movement codes"):
        motion_metrics(bad)


def test_kappa_and_icc_known_cases():
    assert cohen_kappa(["a", "b", "a"], ["a", "b", "a"]) == pytest.approx(1.0)
    assert cohen_kappa(["a", "b", "a"], ["b", "b", "a"]) < 1.0
    x = [1.0, 2.0, 3.0, 4.0]
    assert icc_2_1(x, x) == pytest.approx(1.0)
    assert icc_2_1(x, [1.2, 2.1, 2.9, 4.2]) < 1.0


def test_synthetic_double_coding_meets_targets():
    ratings = syn.install_motion_ratings(24, seed=43)
    rel = reliability(ratings)
    assert rel["n_paired"] > 0
    assert rel["kappa"] >= 0.80 and rel["kappa_ok"]
    assert rel["duration_icc"] >= 0.90 and rel["icc_ok"]
    assert 0.0 < rel["code_agreement"] < 1.0
    assert rel["kappa"] < 1.0


def test_sensor_agreement_reports_bias_and_error():
    human = [1.0, 2.0, 3.0, 4.0]
    same = sensor_agreement(human, human)
    assert same["bias"] == 0.0 and same["mae"] == 0.0 and same["corr"] == pytest.approx(1.0)
    biased = sensor_agreement(human, np.asarray(human) * 1.1)
    assert biased["bias"] > 0 and biased["relative_mae_pct"] == pytest.approx(10.0)
    with pytest.raises(ValueError):
        sensor_agreement([1.0, 2.0], [1.0])


def test_fusen_install_workflow_passes_gates_and_straddles(tmp_path, monkeypatch):
    monkeypatch.setenv("NBD_OUT_DIR", str(tmp_path))
    monkeypatch.setenv("NBD_CACHE_DIR", str(tmp_path / "empty-cache"))
    run = system.run_workflow("fusen_install")
    assert run["all_passed"], run["refused"]
    assert len(run["checks"]) == 7 and all(c["passed"] for c in run["checks"])
    assert run["data_level"] == "synthetic"
    assert run["surface"]["distinct_outcomes"] >= 2
    k = {row["key"]: row["value"] for row in run["kpis"]}
    assert k["waste_after_kg"] < k["waste_before_kg"]
    assert k["net_benefit_nok"] > 0
    assert k["installer_bonus_nok"] > 0
    assert k["rework_after_pct"] <= 3.5
    assert 0.0 < k["motion_waste_after_share"] < k["motion_waste_before_share"]
    assert k["rater_kappa"] >= 0.80 and k["rater_icc"] >= 0.90
    assert k["motion_codes"] == 11
    csv = pd.read_csv(tmp_path / "system" / run["run_id"] / "result.csv")
    assert "selected" in csv.columns and csv["selected"].any()
    assert {"precut_kit", "standard_work", "quality_checklist"} <= set(csv["measure"])
    brief = (tmp_path / "system" / run["run_id"] / "brief.html").read_text(encoding="utf-8")
    assert "FUSen" in brief and "synthetic" in brief and "Data inputs" in brief


def test_incentive_share_trades_bonus_against_net_benefit():
    base = fusen_install.run(incentive_share=0.0)
    high = fusen_install.run(incentive_share=0.4)
    assert base.kpis["installer_bonus_nok"] == 0.0
    assert high.kpis["installer_bonus_nok"] > base.kpis["installer_bonus_nok"]
    assert high.kpis["net_benefit_nok"] < base.kpis["net_benefit_nok"]
    assert high.kpis["verified_saving_nok"] == pytest.approx(base.kpis["verified_saving_nok"])


def test_quality_guardrail_blocks_bonus():
    r = fusen_install.run(incentive_share=0.5, rework_guardrail_pct=0.0)
    assert r.kpis["verified_saving_nok"] > 0
    assert r.kpis["installer_bonus_nok"] == 0.0
    assert r.kpis["net_benefit_nok"] == pytest.approx(
        r.kpis["verified_saving_nok"] - r.kpis["intervention_cost_nok"])
    zero = fusen_install.run(budget_nok=0.0, incentive_share=0.5)
    assert zero.kpis["verified_saving_nok"] == 0.0 and zero.kpis["installer_bonus_nok"] == 0.0
