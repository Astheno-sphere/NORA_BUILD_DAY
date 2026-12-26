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
    distances = [float(np.linalg.norm(points - c, axis=1).sum()) for c in candidates]
    best = candidates[np.argmin(distances)]
    samples = []
    for i in range(p["repeats"]):
        draws = (rng.lognormal(-.02, .2, len(points)), rng.random(len(points)),
                 float(rng.uniform(0, len(points)*p["install_min"]/p["crews"])))
        a = replay(p, points, candidates[0], draws, False)
        b = replay(p, points, best, draws, True)
        if not i:
            before, after = a, b
        samples.append([a["makespan"], b["makespan"]])
    times = np.array(samples)
    return dict(params=p, before=before, after=after, samples=samples, staging_cost_m=distances,
                audit=dict(seed=p["seed"], evidence="Seeded synthetic team replay",
                           solver_status="Enumerated staging by total loaded distance", gap=0,
                           baseline=before["makespan"], violations=[],
                           uncertainty=np.quantile(times[:,0]-times[:,1], [.05,.5,.95]).tolist()))

