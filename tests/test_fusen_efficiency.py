from nbd.solutions.fusen_efficiency import (EfficiencyParams, baseline_cells,
    before_after, synthetic_jobs)

def test_before_after_saves_and_cuts_waste():
    r = before_after(synthetic_jobs(), EfficiencyParams())
    assert r["cost_after_nok"] < r["cost_before_nok"]
    assert r["waste_kg_after"] < r["waste_kg_before"]
    assert r["rework_after"] < r["rework_before"]
    assert r["label"] == "synthetic job ledger demo"

def test_baseline_cells_label_thin():
    cells = baseline_cells(synthetic_jobs())
    assert {"median_h_per_kwp", "p90_h_per_kwp", "thin_cell"} <= set(cells.columns)
