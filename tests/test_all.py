import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np
import pytest

from nbd.engines.optimise import battery_dispatch, knapsack_select, speed_plan
from nbd.provenance import input_label, overall_level
from nbd.solutions import SOLUTIONS


def test_battery_never_worse_than_no_battery():
    rng = np.random.default_rng(0)
    price = rng.uniform(0.3, 2.0, 48)
    load = rng.uniform(50, 150, 48)
    r = battery_dispatch(price, load, cap_kwh=100, p_kw=50, peak_tariff_nok_per_kw=10)
    assert r["cost"] <= r["base_cost"] + 1e-6
    assert r["soc"].min() >= -1e-6 and r["soc"].max() <= 100 + 1e-6


def test_knapsack_respects_budget_and_beats_greedy_case():
    m = knapsack_select(np.array([5, 4, 3]), np.array([4, 3, 2]), 5)
    assert m.tolist() == [False, True, True]


def test_speed_plan_saves_fuel_with_slack():
    r = speed_plan(np.array([100.0, 300.0]), np.array([10.0, 20.0]), total_slack_h=2)
    assert r["fuel_t"].sum() < r["base_fuel_t"].sum()


@pytest.mark.parametrize("name", list(SOLUTIONS))
def test_every_solution_runs_offline(name, tmp_path):
    r = SOLUTIONS[name]()
    assert r.kpis and r.approach and r.pilot
    assert r.save(tmp_path).exists()
    assert r.data_inputs, f"{name} has no per-input provenance"
    assert r.data_source == input_label(r.data_inputs)
    assert overall_level(r.data_inputs) in ("live", "cache", "synthetic", "mixed", "labelled")
    assert all(i["level"] in ("live", "cache", "synthetic", "labelled") for i in r.data_inputs)
