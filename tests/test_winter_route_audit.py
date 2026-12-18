"""Independent route-audit adversaries: incomplete service is not a saving."""
import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np
import pandas as pd
import pytest

from nbd import backtest
from nbd.solutions import vegvesen_winter as winter


@pytest.fixture
def distance():
    return np.array([[0., 1., 2., 3.], [1., 0., 2., 4.],
                     [2., 2., 0., 1.], [3., 4., 1., 0.]])


def test_route_audit_checks_full_service_shift_and_report(distance):
    audit = winter._audit_routes([[1, 2], [3]], distance, 3, 2, 6,
                                 reported_unserved=[])
    assert audit.feasible
    assert audit.lengths == (5.0, 6.0)
    assert not winter._audit_routes([[1, 2], [3]], distance, 3, 2, 5.5).feasible
    assert not winter._audit_routes([[1, 2], [3]], distance, 3, 2, 6,
                                    reported_unserved=[3]).feasible
    assert not winter._audit_routes([[1, 2, 2], [3]], distance, 3, 2, 15).feasible
    assert not winter._audit_routes([[1], [3]], distance, 3, 2, 15,
                                    reported_unserved=[2]).feasible
    assert not winter._audit_routes([[True, 2], [3]], distance, 3, 2, 15).feasible
    assert not winter._audit_routes([[1, 2, 3]], distance, 3, 2, 15).feasible
    assert not winter._audit_routes([[1, 2], [4]], distance, 3, 2, 15).feasible


def test_unserved_optimized_plan_has_no_comparison_or_assignment(monkeypatch):
    monkeypatch.setattr(winter.live, "traffic_points", lambda *a: (None, "synthetic"))
    calls = []

    def solver(D, *_a, n_vehicles, **_kw):
        calls.append(len(D))
        nodes = list(range(1, len(D)))
        if len(calls) == 1:
            skipped = [nodes.pop()]
        else:
            skipped = []
        return [nodes] + [[] for _ in range(n_vehicles - 1)], {
            "solver": "test", "unserved": skipped,
        }

    monkeypatch.setattr(winter, "solve_cvrp", solver)
    result = winter.run(n_segments=3, n_trucks=1, shift_km=1000.0, fast=True)
    assert result.kpis["baseline_feasible"] == 1
    assert result.kpis["optimised_feasible"] == 0
    assert result.kpis["segments_unserved"] == 1
    assert not {"km_saved_pct", "total_km_optimised", "hours_to_clear_A_roads_optimised"} & result.kpis.keys()
    assert (result.table["truck_optimised"] == -1).all()
    assert any("ABSTAIN from distance-saving" in note for note in result.assumptions)


def test_infeasible_baseline_no_assignment_or_savings(monkeypatch):
    monkeypatch.setattr(winter.live, "traffic_points", lambda *a: (None, "synthetic"))

    def solver(D, *_a, n_vehicles, **_kw):
        return [list(range(1, len(D)))] + [[] for _ in range(n_vehicles - 1)], {
            "solver": "test", "unserved": [],
        }

    monkeypatch.setattr(winter, "solve_cvrp", solver)
    result = winter.run(n_segments=3, n_trucks=1, shift_km=1.0, fast=True)
    assert result.kpis["baseline_feasible"] == 0
    assert result.kpis["optimised_feasible"] == 0
    assert "km_saved_pct" not in result.kpis
    assert "hours_to_clear_A_roads_baseline" not in result.kpis
    assert (result.table["truck_baseline"] == -1).all()


def test_backtest_abstains_and_gate_rejects_unserved_route(monkeypatch):
    from nbd.backtest_gate import check_records

    def solver(D, *_a, n_vehicles, **_kw):
        return [[] for _ in range(n_vehicles)], {"unserved": list(range(1, len(D)))}

    monkeypatch.setattr(backtest, "solve_cvrp", solver)
    result = backtest.backtest_vegvesen_winter()
    assert result["status"] == "abstain"
    assert result["chosen_value"] is None
    assert result["regret"] is None
    assert result["oracle_value"] is None
    assert result["calibration"]["passed"] is False
    errors = check_records([result], {"workflows": {"vegvesen_winter": {
        "max_regret": 350., "calibration_min": 1., "calibration_max": 1.,
    }}})
    assert any("regret is not finite" in error for error in errors)
    assert any("calibration marked failed" in error for error in errors)
