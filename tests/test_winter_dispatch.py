from nbd.engines.winter_lab import run


def test_bundles_bays_and_probes():
    r = run(dict(hours=2, trucks=4, probes=[[0,0,-2,.42]], relief_hours=[1]))
    fixed = r["runs"][0]
    assert fixed["friction_mae"] is not None
    assert any(len(j["serviced"]) > 1 for j in fixed["jobs"])
    for h in range(2):
        jobs = [j for j in fixed["jobs"] if j["hour"] == h]
        targets = [e for j in jobs for e in j["serviced"]]
        assert len(targets) == len(set(targets))
        loads = sorted((j["start"]+j["queue_min"],j["start"]+j["reload"]) for j in jobs if j["reload"])
        assert all(a[1] <= b[0] for a,b in zip(loads, loads[1:]))
