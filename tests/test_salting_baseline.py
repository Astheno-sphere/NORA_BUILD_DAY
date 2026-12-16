from nbd.solutions.salting_baseline import (SaltingParams, baseline_cells,
    before_after, rule_dose_g_m2, synthetic_ledger, weather_factor)

def test_rule_never_below_manual_floor():
    p = SaltingParams()
    for cls, floor in p.manual_floor_g_m2.items():
        for temp in (-15, -5, 0, 3):
            assert rule_dose_g_m2(cls, temp, 0.0, False, p) >= floor
            assert rule_dose_g_m2(cls, temp, 5.0, True, p) <= p.dose_cap_g_m2

def test_weather_factor_bounded_and_monotone():
    assert weather_factor(3, 0) == 1.0
    assert weather_factor(-5, 2) > weather_factor(0, 0)

def test_before_after_demo_saves_with_zero_floor_violations():
    r = before_after(synthetic_ledger(), SaltingParams())
    assert r["floor_violations_after"] == 0
    assert r["cost_after_nok"] < r["cost_before_nok"]
    assert r["label"] == "synthetic ledger demo"

def test_baseline_cells_label_thin_cells():
    cells = baseline_cells(synthetic_ledger())
    assert {"median", "p90", "thin_cell"} <= set(cells.columns)
    assert cells["thin_cell"].any()
