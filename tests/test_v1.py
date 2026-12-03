import os

os.environ["NBD_OFFLINE"] = "1"

import numpy as np

from nbd import companies as co
from nbd.cli import main
from nbd.engines.ensemble import run_ensemble
from nbd.engines.routing import distance_matrix, heuristic_cvrp, route_length, solve_cvrp
from nbd.engines.weather import psv_effect, synthetic_hs, wait_for_window, weather_windows
from nbd.solutions import COMPANY_OF, SOLUTIONS


def test_ensemble_paired_compare():
    sc = [{"x": float(x)} for x in np.random.default_rng(0).normal(10, 3, 50)]
    ens = run_ensemble({"a": lambda s: {"cost": s["x"]}, "b": lambda s: {"cost": s["x"] + 1}}, sc)
    c = ens.compare("a", "b", "cost")
    assert abs(c.mean_diff + 1) < 1e-9 and c.ci_low == c.ci_high == -1 and c.p_a_better == 1


def test_cvrp_serves_everyone_within_capacity():
    rng = np.random.default_rng(1)
    lon, lat = 7 + rng.random(12) * 0.5, 62.6 + rng.random(12) * 0.3
    D = distance_matrix(lon, lat)
    demand = np.r_[0, np.ones(11)]
    routes, info = solve_cvrp(D, demand, capacity=4, n_vehicles=3, time_limit_s=2)
    assert not info["unserved"] and all(len(r) <= 4 for r in routes)
    h, unserved = heuristic_cvrp(D, demand, 4, 3)
    assert not unserved and info["total_km"] <= sum(route_length(r, D) for r in h) + 1e-6


def test_weather_windows_and_psv_bands():
    hs = np.array([2, 2, 5, 5, 2, 2, 2, 2])
    assert weather_windows(hs, 4.5, 3) == [(4, 8)]
    assert wait_for_window(hs, 0, 4.5, 3) == 4
    assert psv_effect(5.0)["wow"] is True and psv_effect(1.0)["service_factor"] == 1.0
    assert synthetic_hs(48, seed=1)["hs_m"].min() > 0


def test_company_db_links_to_solutions():
    db = co.load()
    assert set(db["companies"]) == set(COMPANY_OF.values())
    for k, c in db["companies"].items():
        assert set(c["solutions"]) <= set(SOLUTIONS), k
        for f in c.get("facts", []):
            assert f["source"].startswith("http"), (k, f)


def test_cli_commands_run(capsys):
    assert main(["companies"]) == 0
    assert main(["companies", "vegvesen"]) == 0
    assert main(["sources"]) == 0
    assert "Statens vegvesen" in capsys.readouterr().out
