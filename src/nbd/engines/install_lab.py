"""Paired team-level roof installation scenarios with a shared crane."""
import heapq
import numpy as np

# 🔴 MANUAL: replace synthetic rates, geometry, stoppages and defect probabilities with consented team aggregates.
DEFAULTS = dict(seed=41, columns=10, rows=6, crews=3, crane_min=2., install_min=6.,
                learning=.12, defect=.08, weather_min=12., panel_kg=22., walk_m_min=50.,
                repeats=40)


def replay(p, points, stage, draws, improved):
    durations, defects, closure = draws
    # One common weather halt. Pause each resource's work clock during closure.
    def advance(t, minutes):
        if t >= closure + p["weather_min"] or t + minutes <= closure:
            return t + minutes
        return min(t, closure) + minutes + p["weather_min"]

    ready = [(0., c) for c in range(p["crews"])]
    free = 0.
    jobs = []
    order = sorted(range(len(points)), key=lambda i: (
        points[i][1], -points[i][0] if improved and (i // p["columns"]) % 2 else points[i][0]))
    last = [stage] * p["crews"]
    experience = [0] * p["crews"]
    for i in order:
        request, c = heapq.heappop(ready)
        start = max(free, request)
        free = advance(start, p["crane_min"])
        distance = float(np.linalg.norm(last[c] - stage) + np.linalg.norm(stage - points[i]))
        walk = distance / p["walk_m_min"]
        experience[c] += 1
        work = float(p["install_min"] * durations[i] * experience[c] ** -p["learning"])
        repair = work if defects[i] < p["defect"] else 0.
        fit = advance(free, walk)
        finish = advance(fit, work + repair)
        halt = max(0., finish - start - walk - work - repair - p["crane_min"])
        jobs.append(dict(panel=i, crew=c+1, x=float(points[i, 0]), y=float(points[i, 1]),
                         request=request, start=start, lift_end=free, fit=fit, end=finish,
                         queue=start-request, walking=walk, distance=distance, assembly=work,
                         weather=halt, rework=repair, handling_kg_m=float(
                             p["panel_kg"] * np.linalg.norm(stage - points[i]))))
        heapq.heappush(ready, (finish, c))
        last[c] = points[i]
    totals = {key: sum(j[key] for j in jobs) for key in
              ("queue", "walking", "distance", "assembly", "weather", "rework", "handling_kg_m")}
    replaced = sum(j["rework"] > 0 for j in jobs)
    waste = {key: totals[key] for key in ("queue", "walking", "weather", "rework")}
    return dict(jobs=jobs, stage=stage.tolist(), totals=totals, bottleneck=max(waste, key=waste.get),
                installed_kg=len(points)*p["panel_kg"], discarded_kg=replaced*p["panel_kg"],
                makespan=max(j["end"] for j in jobs), closure=closure)


def run(params: dict) -> dict:
    p = {**DEFAULTS, **params}
    observations = p.pop("observations", [])
    if observations:
        # 🔴 MANUAL: approve anonymised team summaries. Records must be per-panel
        # times for a common team setup with a separate observed lift duration.
        if not isinstance(observations, list) or not 3 <= len(observations) <= 1000:
            raise ValueError("Provide 3–1000 aggregate observations")
        for r in observations:
            if set(r) != {"install_min","crane_min","panels","defects"} or not all(
                    type(v) in (float, int) and np.isfinite(v) for v in r.values()):
                raise ValueError("Expected only numeric install_min, crane_min, panels and defects")
            if (min(r["install_min"],r["crane_min"],r["panels"]) <= 0
                    or not 0 <= r["defects"] <= r["panels"] or r["panels"] % 1 or r["defects"] % 1):
                raise ValueError("Invalid observation")
        # Treat supplied times as empirical rates. Do not count learning twice.
        for key in ("install_min","crane_min"):
            p[key] = float(np.average([r[key] for r in observations], weights=[r["panels"] for r in observations]))
        p["learning"] = 0.
        p["defect"] = sum(r["defects"] for r in observations)/sum(r["panels"] for r in observations)
    for k in DEFAULTS:
        if not np.isfinite(p[k]) or p[k] < 0:
            raise ValueError(k)
    for key, limit in [("columns",24), ("rows",16), ("crews",12), ("repeats",100)]:
        if not 1 <= p[key] <= limit or int(p[key]) != p[key]:
            raise ValueError(key)
        p[key] = int(p[key])
    if max(p["learning"], p["defect"]) > 1 or min(
            p["crane_min"], p["walk_m_min"], p["install_min"], p["panel_kg"]) <= 0:
        raise ValueError("Check times, speed, mass and fractions")
    rng = np.random.default_rng(int(p["seed"]))
    points = np.array([[x + .5, 2*y + 1.] for y in range(p["rows"]) for x in range(p["columns"])])
    candidates = np.array([[float(x), 0.] for x in range(p["columns"]+1)])
    blocked = p.get("blocked_stages", [])
    radius = float(p.get("reach_m", 100))
    if (not np.isfinite(radius) or radius <= 0 or not isinstance(blocked, list)
            or any(type(i) != int or not 0 <= i <= p["columns"] for i in blocked)):
        raise ValueError("Check excluded staging indices and crane reach")
    candidates = np.array([c for i,c in enumerate(candidates)
                           if i not in blocked and np.linalg.norm(c-points,axis=1).max() <= radius])
    if not len(candidates):
        raise ValueError("No permitted staging point reaches every panel")
    distances = [float(np.linalg.norm(points - c, axis=1).sum()) for c in candidates]
    best = candidates[np.argmin(distances)]
    samples = []
    for i in range(p["repeats"]):
        draws = (rng.lognormal(-.02, .2, len(points)), rng.random(len(points)),
                 float(rng.uniform(0, len(points)*p["install_min"]/p["crews"])))
        if observations:
            j = int(rng.integers(len(observations)))
            obs = observations[j]
            draws = (np.full(len(points), obs["install_min"]/p["install_min"]), draws[1], draws[2])
        a = replay(p, points, candidates[0], draws, False)
        b = replay(p, points, best, draws, True)
        if not i:
            before, after = a, b
        samples.append([a["makespan"], b["makespan"]])
    times = np.array(samples)
    return dict(calibration_rows=len(observations), permitted_stages=candidates.tolist(), params=p, before=before, after=after, samples=samples, staging_cost_m=distances,
                audit=dict(seed=p["seed"], evidence="Unverified team summaries + simulation" if observations else "Seeded synthetic team replay",
                           solver_status="Enumerated staging by total loaded distance", gap=0,
                           baseline=before["makespan"], violations=[],
                           uncertainty=np.quantile(times[:,0]-times[:,1], [.05,.5,.95]).tolist()))


