"""Offline sensitivity and installation event invariants."""
import numpy as np
import pytest

from nbd.solutions import fusen_install, vegvesen


def test_shared_hoist_queue_and_partial_batch():
    events = fusen_install.simulate_installation([2, 2, 2, 2, 2], 2, 3, 2)
    assert events.panels.tolist() == [2, 2, 1]
    assert events.crew.tolist() == [1, 2, 1]
    assert events.queue_min.tolist() == [0, 3, 0]
    assert events.finish_min.tolist() == [7, 10, 12]
    with pytest.raises(ValueError):
        fusen_install.simulate_installation([1, -2], 2, 1, 1)


def test_modelled_only_and_no_action_replay():
    metrics = fusen_install.run(budget_nok=0).kpis
    assert metrics["field_verified"] == 0
    assert "verified_saving_nok" not in dict(metrics)
    assert metrics["modelled_saving_nok"] == 0
    assert metrics["cycle_makespan_before_min"] == metrics["cycle_makespan_after_min"]


def test_shape_moments():
    assert vegvesen._eb_shape(np.array([0, 4]), np.array([2, 2])) == pytest.approx(2)
    assert vegvesen._eb_shape(np.array([2, 2]), np.array([2, 2])) == 1e6


def test_budget_and_effect_scenarios(monkeypatch):
    monkeypatch.setattr(vegvesen.live, "nvdb_objects", lambda *args: (None, "synthetic"))
    result = vegvesen.run(budget_mnok=20, measure_effect=0.25, effect_spread=0.30)
    k = result.kpis
    assert k["avoided_accidents_5y_low"] == 0
    assert k["avoided_accidents_5y_high"] == pytest.approx(2.2 * k["avoided_accidents_5y_optimised"])
    assert k["budget_remaining_mnok"] >= -1e-6
    assert k["budget_used_mnok"] + k["budget_remaining_mnok"] == pytest.approx(20)
    with pytest.raises(ValueError):
        vegvesen.run(effect_spread=-0.1)
