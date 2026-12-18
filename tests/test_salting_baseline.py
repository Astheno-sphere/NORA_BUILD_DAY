import numpy as np
import pandas as pd
import pytest

from nbd.solutions.salting_baseline import (SaltingParams, baseline_cells,
    before_after, historical_baseline, rule_dose_g_m2, synthetic_ledger, weather_factor)


def test_legacy_synthetic_arithmetic_stays_within_assumed_floor_and_cap():
    p = SaltingParams()
    for cls, floor in p.manual_floor_g_m2.items():
        for temp in (-15, -5, 0, 3):
            assert rule_dose_g_m2(cls, temp, 0.0, False, p) >= floor
            assert rule_dose_g_m2(cls, temp, 5.0, True, p) <= p.dose_cap_g_m2


def test_weather_factor_bounded_and_monotone():
    assert weather_factor(3, 0) == 1.0
    assert weather_factor(-5, 2) > weather_factor(0, 0)


def test_synthetic_comparison_never_claims_saving():
    r = before_after(synthetic_ledger(), SaltingParams())
    assert r["assumed_floor_violations_after"] == 0
    assert r["cost_after_nok"] < r["cost_before_nok"]
    assert r["label"] == "synthetic ledger demo"
    assert r["hypothetical_cost_difference_nok"] > 0
    assert r["saving_nok"] is None
    assert r["saving_pct_of_demo"] is None
    assert r["status"] == "abstain"
    assert not r["operational_use_allowed"]


def test_baseline_cells_label_thin_cells():
    cells = baseline_cells(synthetic_ledger())
    assert {"median", "p90", "thin_cell"} <= set(cells.columns)
    assert cells["thin_cell"].any()


def _historical_fixture():
    return pd.DataFrame({"event_id": ["a", "b"], "road_class": ["a", "a"],
                         "aadt": [100, 0], "cost_nok": [100., 900.], "lane_km": [1., 9.]})


def test_observed_data_cannot_enter_hypothetical_replay():
    with pytest.raises(ValueError, match="synthetic replay only"):
        before_after(_historical_fixture(), SaltingParams())


def test_observed_baseline_includes_zero_aadt_and_exposure_weighted_rate():
    cells = historical_baseline(_historical_fixture(), source_ref="test-ledger-fixture")
    assert len(cells) == 1
    assert cells["n_events"].iloc[0] == 2
    assert cells["weighted_cost_per_lane_km"].iloc[0] == 100
    assert cells["total_cost_nok"].iloc[0] == 1000
    assert cells["source_ref"].iloc[0] == "test-ledger-fixture"


@pytest.mark.parametrize("column,value", [("cost_nok", np.nan), ("cost_nok", -1),
                                         ("lane_km", 0), ("lane_km", np.inf),
                                         ("aadt", -1), ("aadt", np.nan)])
def test_historical_baseline_fails_closed_on_invalid_numbers(column, value):
    events = _historical_fixture()
    events.loc[0, column] = value
    with pytest.raises(ValueError):
        historical_baseline(events, source_ref="test-ledger-fixture")


def test_historical_baseline_rejects_duplicate_events_and_synthetic_origin():
    events = _historical_fixture()
    events.loc[0, "event_id"] = events.loc[1, "event_id"]
    with pytest.raises(ValueError, match="duplicate"):
        historical_baseline(events, source_ref="fixture")
    events = synthetic_ledger()
    events["event_id"] = events["stretch"]
    with pytest.raises(ValueError, match="synthetic"):
        historical_baseline(events, source_ref="fixture")


def test_invalid_assumed_parameter_pair_and_nonfinite_input():
    with pytest.raises(ValueError):
        SaltingParams(dose_cap_g_m2=1.0)
    with pytest.raises(ValueError):
        weather_factor(np.nan, 0)
    with pytest.raises(ValueError):
        synthetic_ledger(0)


def test_historical_baseline_rejects_simulated_origin():
    events = _historical_fixture()
    events.attrs["data_origin"] = "simulation"
    with pytest.raises(ValueError, match="simulated"):
        historical_baseline(events, source_ref="fixture")
