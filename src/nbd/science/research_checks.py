"""Independent arithmetic screens over exported fields. Passing cannot grant field status."""
from math import isclose


def screens(model, r):
    checks = {}
    if model == "solar":
        s = r["series"]
        checks["hours"] = len(r["time"]) in (8760, 8784)
        checks["aligned"] = all(len(v) == len(r["time"]) for v in s.values())
        checks["ac_balance"] = all(abs(a+b+c-d-e-f) < 0.00005 for a,b,c,d,e,f in
            zip(*(s[k] for k in ("pv","imported","discharge","load","charge","exported"))))
        checks["exclusive"] = all(not (a > 0 and b > 0) for a,b in zip(s["charge"], s["discharge"]))
        checks["soc"] = all(-1e-5 <= v <= r["size"][1]+1e-5 for v in s["soc"])
    elif model == "safety":
        cost = sum(s["cost"] for s in r["segments"] if s["funded"])
        checks["budget"] = cost <= r["budget"]+1e-6 and isclose(cost, r["spend"], abs_tol=1e-6)
        checks["intervals"] = all(s[k] == sorted(s[k]) for s in r["segments"] for k in ("risk","predictive"))
    elif model == "install":
        for kind in ("before", "after"):
            jobs = r[kind]["jobs"]
            checks[kind+"_crane"] = all(a["lift_end"] <= b["start"]+1e-8 for a,b in zip(jobs,jobs[1:]))
            checks[kind+"_coverage"] = sorted(j["panel"] for j in jobs) == list(range(r["params"]["rows"]*r["params"]["columns"]))
    elif model == "winter":
        g = r["network"]
        forbidden = {tuple(pair) for pair in g.get("forbidden", [])}
        for scenario in r["runs"]:
            ok = True
            for job in scenario["jobs"]:
                path = job["path"]
                edges = g["edges"]
                ok &= bool(path) and edges[path[0]][0] == edges[path[-1]][1] == 0 and job["edge"] in path
                ok &= all(edges[a][1] == edges[b][0] and (a,b) not in forbidden for a,b in zip(path,path[1:]))
            checks[scenario["policy"]+"_legal_paths"] = ok
            checks[scenario["policy"]+"_nonnegative"] = all(
                min(row[k] for k in ("water_mm","snow_mm","salt_g_m2","runoff_kg")) >= -1e-7 for row in scenario["rows"])
    return checks
