"""Phase two acceptance cases. Draft only. No network or operational thresholds."""
from copy import deepcopy

import pytest

from nbd.science.experiments import execute, verify
from nbd.science.research_checks import screens


@pytest.mark.parametrize("model,params", [
    ("winter", {"hours": 3, "trucks": 2, "failure_hour": 1, "failure_truck": 0}),
    ("safety", {"budget": 20, "seed": 52}),
    ("install", {"rows": 3, "columns": 4, "repeats": 3}),
])
def test_replay_and_evidence(model, params):
    packet = execute(model, params)
    assert not packet["record"]["operational_release"]
    assert all(verify(packet, replay=True).values())
    altered = deepcopy(packet)
    altered["record"]["parameters"]["seed"] = 999
    assert not verify(altered)["input"]
    altered = deepcopy(packet)
    altered["result"]["audit"]["baseline"] = "changed"
    assert not verify(altered)["output"]


def test_disabled_fleet_cannot_be_a_successful_fixed_plan():
    result = execute("winter", {"hours": 1, "available": 0})["result"]
    fixed = next(s for s in result["runs"] if s["policy"] == "fixed")
    assert fixed["missed"] and not fixed["frontier"] and not fixed["jobs"]


def test_withheld_budget():
    r = execute("safety", {"budget": 0})["result"]
    assert r["spend"] == 0
    assert not any(s["funded"] for s in r["segments"])


def test_partial_customer_year_refused():
    with pytest.raises(ValueError):
        execute("solar", {"csv": "time,load_kw\n2023-01-01T00:00:00+01:00,7\n"})


def test_leap_year_and_independent_balance():
    r = execute("solar", {"year": 2024})["result"]
    assert len(r["time"]) == 8784
    r["series"]["load"][0] += 1
    assert not screens("solar", r)["ac_balance"]


def test_material_balance():
    result = execute("install", {"defect": 0, "repeats": 2})["result"]
    p = result["params"]
    for layout in ("before", "after"):
        sample = result[layout]
        assert sample["installed_kg"] == p["rows"] * p["columns"] * p["panel_kg"]
        assert sample["discarded_kg"] == 0
